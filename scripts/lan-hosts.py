#!/usr/bin/env python3
"""Compare lib/hosts.toml with the UCG's DHCP reservations and live clients.

    lan-hosts.py check [--hosts FILE]           report drift; exit 1 if any
    lan-hosts.py apply [--hosts FILE] [--yes]   create or fix reservations
    lan-hosts.py dump                           print the UCG's clients as TOML hints

Credentials come from the environment, with the names the unifi-network MCP
server uses: UNIFI_NETWORK_HOST, UNIFI_NETWORK_USERNAME, UNIFI_NETWORK_PASSWORD,
UNIFI_NETWORK_VERIFY_SSL. Set UNIFI_ENV_FILE to read them from a KEY=value file.
Standard library only, so it runs on any host without a virtualenv.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import ssl
import sys
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_HOSTS = REPO / "lib" / "hosts.toml"
SITE = "default"


def load_env_file(path: str) -> None:
    """Export KEY=value lines from path, keeping values already set."""
    for raw in Path(path).read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


class Controller:
    """A logged-in session on a UniFi OS console (the UCG)."""

    def __init__(self) -> None:
        """Log in with the UNIFI_NETWORK_* credentials."""
        if env_file := os.environ.get("UNIFI_ENV_FILE"):
            load_env_file(env_file)
        try:
            self.base = "https://" + os.environ["UNIFI_NETWORK_HOST"]
            user = os.environ["UNIFI_NETWORK_USERNAME"]
            password = os.environ["UNIFI_NETWORK_PASSWORD"]
        except KeyError as missing:
            sys.exit(f"missing {missing.args[0]}: set it or UNIFI_ENV_FILE")
        context = ssl.create_default_context()
        if os.environ.get("UNIFI_NETWORK_VERIFY_SSL", "true").lower() in ("0", "false", "no"):
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=context),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )
        self.csrf = ""
        self._request("POST", "/api/auth/login", {"username": user, "password": password})

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method)
        request.add_header("Content-Type", "application/json")
        request.add_header("User-Agent", "lan-hosts/1")
        if self.csrf:
            request.add_header("X-CSRF-Token", self.csrf)
        try:
            with self.opener.open(request, timeout=30) as response:
                self.csrf = (
                    response.headers.get("X-Updated-CSRF-Token")
                    or response.headers.get("X-CSRF-Token")
                    or self.csrf
                )
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            detail = error.read(300).decode(errors="replace")
            sys.exit(f"{method} {path}: HTTP {error.code} {detail}")
        except urllib.error.URLError as error:
            sys.exit(f"{method} {path}: {error.reason}")

    def network(self, path: str, method: str = "GET", body: dict | None = None) -> list[dict]:
        """Call the Network application's API for the default site; return its data list."""
        return self._request(method, f"/proxy/network/api/s/{SITE}/{path}", body).get("data", [])


@dataclass
class Host:
    """One machine from hosts.toml."""

    name: str
    ip: str
    mac: str | None
    reserve: bool
    static: bool


def load_hosts(path: Path) -> list[Host]:
    """Read hosts.toml into Host records."""
    hosts = []
    for name, entry in tomllib.loads(path.read_text()).items():
        mac = entry.get("mac")
        static = entry.get("static", False)
        reserve = entry.get("reserve", mac is not None and not static)
        hosts.append(Host(name, entry["ip"], mac.lower() if mac else None, reserve, static))
    return hosts


def compare(
    hosts: list[Host], known: list[dict], active: list[dict]
) -> tuple[list[str], list[tuple[Host, dict | None]]]:
    """Return problems, and the reservations to create or fix."""
    by_mac = {c["mac"].lower(): c for c in known}
    live = {c["mac"].lower(): c.get("ip") for c in active}
    at_ip = {c.get("ip"): c["mac"].lower() for c in active if c.get("ip")}
    problems: list[str] = []
    fixes: list[tuple[Host, dict | None]] = []
    declared = {h.mac for h in hosts if h.mac}

    for host in hosts:
        holder = at_ip.get(host.ip)
        if holder and host.mac and holder != host.mac:
            problems.append(f"{host.name}: {host.ip} is in use by {holder}, not {host.mac}")
        if not host.mac:
            if host.reserve:
                problems.append(f"{host.name}: reserve = true but no mac")
            elif not host.static:
                seen = f"; {holder} holds {host.ip} now" if holder else ""
                problems.append(f"{host.name}: no mac, so {host.ip} is not reserved{seen}")
            continue
        client = by_mac.get(host.mac)
        if host.reserve:
            fixed = client.get("fixed_ip") if client and client.get("use_fixedip") else None
            if fixed != host.ip:
                have = f"reserved {fixed}" if fixed else "no reservation"
                problems.append(f"{host.name}: want {host.ip}, UCG has {have}")
                fixes.append((host, client))
        ip_now = live.get(host.mac)
        if ip_now and ip_now != host.ip:
            problems.append(f"{host.name}: online at {ip_now}, hosts.toml says {host.ip}")

    for client in known:
        mac = client["mac"].lower()
        if client.get("use_fixedip") and mac not in declared:
            label = client.get("name") or client.get("hostname") or mac
            problems.append(
                f"UCG reserves {client.get('fixed_ip')} for {label} ({mac}), not in hosts.toml"
            )
    return problems, fixes


def apply(ctl: Controller, fixes: list[tuple[Host, dict | None]], yes: bool) -> None:
    """Show the reservation changes, confirm, then write them to the UCG."""
    networks = ctl.network("rest/networkconf")
    default_net = next(
        (
            n["_id"]
            for n in networks
            if n.get("purpose") == "corporate" and n.get("name") == "Default"
        ),
        None,
    )
    if not default_net:
        sys.exit("cannot find the Default network")
    for host, _ in fixes:
        print(f"{host.name}: reserve {host.ip} for {host.mac}")
    if not fixes:
        print("nothing to apply")
        return
    if not yes and input("apply these reservations? [y/N] ").strip().lower() != "y":
        sys.exit("aborted")
    for host, client in fixes:
        body = {
            "use_fixedip": True,
            "fixed_ip": host.ip,
            "network_id": default_net,
            "name": host.name,
        }
        if client:
            ctl.network(f"rest/user/{client['_id']}", "PUT", body)
        else:
            ctl.network("rest/user", "POST", {"mac": host.mac, **body})
        print(f"{host.name}: done")


def main() -> int:
    """Run the command; exit 1 when check finds drift."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=["check", "apply", "dump"])
    parser.add_argument("--hosts", type=Path, default=DEFAULT_HOSTS)
    parser.add_argument("--yes", action="store_true", help="apply without asking")
    args = parser.parse_args()

    ctl = Controller()
    known = ctl.network("rest/user")
    active = ctl.network("stat/sta")

    if args.command == "dump":
        live = {c["mac"].lower(): c.get("ip") for c in active}
        for c in sorted(known, key=lambda c: (c.get("name") or c.get("hostname") or "~").lower()):
            mac = c["mac"].lower()
            fixed = c.get("fixed_ip") if c.get("use_fixedip") else "-"
            name = c.get("name") or c.get("hostname") or "?"
            print(f"{name:24} {mac}  reserved {fixed:15} live {live.get(mac) or '-'}")
        return 0

    problems, fixes = compare(load_hosts(args.hosts), known, active)
    if args.command == "apply":
        apply(ctl, fixes, args.yes)
        return 0
    for line in problems:
        print(line)
    if not problems:
        print("hosts.toml matches the UCG")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
