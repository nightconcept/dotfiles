"""Learn or enforce per-image outbound destinations from Falco connect events.

Falco writes one JSON object per line for each outbound connect made inside a container.
Learn mode records each new (image, destination) pair in a state file. Enforce mode
reports pairs that the allowlist does not cover, at most once a day per pair, to a JSON
events file (read by Wazuh where an agent runs) and to Gotify.

Usage:
    egress_baseline.py run CONFIG.json
    egress_baseline.py export CONFIG.json
"""

import argparse
import datetime
import fnmatch
import ipaddress
import json
import os
import re
import socket
import sys
import time
import tomllib
from pathlib import Path
from typing import Any
from urllib import request

RULE_TAG = "egress_watch"
DAY = 86400
# How often exact allowlist names are resolved, and how long a seen address stays allowed.
# Keeping old addresses absorbs CDN rotation between lookups.
RESOLVE_EVERY = 600
RESOLVE_ON_MISS_EVERY = 60
RESOLVED_KEEP = 7 * DAY
SAVE_EVERY = 30
MAX_PENDING = 200
NOT_AVAILABLE = {"", "<NA>", "N/A"}
ENTRY_KEYS = {"image", "dest", "ports", "proto", "note"}
DOMAIN = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*")


def normalize_image(repository):
    """Key images by repository, with Docker Hub's implicit prefixes removed."""
    image = (repository or "").strip().lower()
    for prefix in ("docker.io/", "index.docker.io/", "registry-1.docker.io/"):
        if image.startswith(prefix):
            image = image[len(prefix) :]
    if image.startswith("library/"):
        image = image[len("library/") :]
    return image


def text_field(fields, name):
    """Return a Falco output field as text, or an empty string when Falco has none."""
    value = fields.get(name)
    if value is None:
        return ""
    value = str(value).strip()
    return "" if value in NOT_AVAILABLE else value


def destination_key(ip, port, proto):
    """Name one destination; IPv6 addresses are bracketed so the port stays readable."""
    host = f"[{ip}]" if ":" in ip else ip
    return f"{host}:{port}/{proto}"


def parse_destination_key(key):
    """Split a destination key back into address, port and protocol."""
    address, proto = key.rsplit("/", 1)
    host, port = address.rsplit(":", 1)
    return host.strip("[]"), int(port), proto


class Connection:
    """One outbound connect reported by Falco."""

    def __init__(self, image, container, ip, port, proto, server_name="", process=""):
        """Hold the fields that identify a destination and the context for a report."""
        self.image = image
        self.container = container
        self.ip = ip
        self.port = port
        self.proto = proto
        self.server_name = server_name.lower().rstrip(".")
        self.process = process

    @property
    def destination(self):
        """The destination key used in state and reports."""
        return destination_key(self.ip, self.port, self.proto)


def parse_event(line):
    """Return the Connection in one Falco JSON line, or None if it is not ours."""
    try:
        event = json.loads(line)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(event, dict) or RULE_TAG not in (event.get("tags") or []):
        return None
    fields = event.get("output_fields") or {}
    try:
        ip = str(ipaddress.ip_address(text_field(fields, "fd.sip")))
        port = int(text_field(fields, "fd.sport"))
    except ValueError:
        return None
    image = normalize_image(text_field(fields, "container.image.repository"))
    if not image:
        image = normalize_image(text_field(fields, "container.image")) or "unknown"
    return Connection(
        image=image,
        container=text_field(fields, "container.name"),
        ip=ip,
        port=port,
        proto=text_field(fields, "fd.l4proto").lower() or "tcp",
        server_name=text_field(fields, "fd.sip.name"),
        process=text_field(fields, "proc.name"),
    )


def system_resolver(name):
    """Resolve a name to every address the system resolver returns."""
    return {str(info[4][0]) for info in socket.getaddrinfo(name, None)}


class Allowlist:
    """Allowed destinations per image repository, from one or more TOML files.

    Each `[[allow]]` table has `image` (a glob or a list of globs), `dest` (a list of
    "*", IP addresses, CIDRs, exact names or `*.suffix` names), and optionally `ports`,
    `proto` and `note`. Exact names are resolved here; a wildcard name matches only a
    name that is known for the address (from Falco or from an exact name's lookup).
    """

    def __init__(self, tables, source="allowlist", resolver=system_resolver, now=time.time):
        """Validate `[[allow]]` tables; names are resolved on the first check."""
        self.entries = [self._entry(table, source) for table in tables]
        self.resolver = resolver
        self.now = now
        self.resolved = {}
        self.last_resolve = None

    @classmethod
    def load(cls, paths, **kwargs):
        """Read and merge allowlist files in order."""
        allowlist = cls([], **kwargs)
        for path in paths:
            data = tomllib.loads(Path(path).read_text())
            unknown = set(data) - {"allow"}
            if unknown:
                raise ValueError(f"{path}: unknown top-level keys {sorted(unknown)}")
            allowlist.entries += [cls._entry(table, str(path)) for table in data.get("allow", [])]
        return allowlist

    @staticmethod
    def _entry(entry, source):
        """Check one table and convert it into matchers."""
        unknown = set(entry) - ENTRY_KEYS
        if unknown or "image" not in entry or "dest" not in entry:
            raise ValueError(f"{source}: allow entry needs image and dest, got {sorted(entry)}")
        images = entry["image"] if isinstance(entry["image"], list) else [entry["image"]]
        protocols = entry.get("proto")
        if isinstance(protocols, str):
            protocols = [protocols]
        matchers = []
        for value in entry["dest"]:
            value = str(value).strip().lower().rstrip(".")
            if value == "*":
                matchers.append(("any", None))
                continue
            try:
                matchers.append(("net", ipaddress.ip_network(value, strict=False)))
                continue
            except ValueError:
                pass
            name = value[2:] if value.startswith("*.") else value
            if not DOMAIN.fullmatch(name):
                raise ValueError(f"{source}: invalid destination {value!r}")
            matchers.append(("suffix", "." + name) if value.startswith("*.") else ("name", name))
        return {
            "images": [normalize_image(image) or "*" for image in images],
            "ports": {int(port) for port in entry["ports"]} if "ports" in entry else None,
            "proto": {p.lower() for p in protocols} if protocols else None,
            "matchers": matchers,
            "note": entry.get("note", ""),
        }

    def names(self):
        """Every exact name in the allowlist."""
        return sorted(
            {value for e in self.entries for kind, value in e["matchers"] if kind == "name"}
        )

    def refresh(self, min_interval=RESOLVE_EVERY):
        """Resolve exact names; keep addresses seen within RESOLVED_KEEP."""
        now = self.now()
        if self.last_resolve is not None and now - self.last_resolve < min_interval:
            return
        self.last_resolve = now
        for name in self.names():
            seen = self.resolved.setdefault(name, {})
            try:
                addresses = self.resolver(name)
            except OSError:
                addresses = set()
            for address in addresses:
                seen[address] = now
            for address, when in list(seen.items()):
                if now - when > RESOLVED_KEEP:
                    del seen[address]

    def known_names(self, connection):
        """Names for the destination: Falco's, plus exact names that resolved to it."""
        names = {connection.server_name} if connection.server_name else set()
        names.update(name for name, seen in self.resolved.items() if connection.ip in seen)
        return names

    def allows(self, connection):
        """Return True if an entry covers this image and destination."""
        ip = ipaddress.ip_address(connection.ip)
        names = self.known_names(connection)
        for entry in self.entries:
            if not any(fnmatch.fnmatchcase(connection.image, g) for g in entry["images"]):
                continue
            if entry["ports"] is not None and connection.port not in entry["ports"]:
                continue
            if entry["proto"] is not None and connection.proto not in entry["proto"]:
                continue
            for kind, value in entry["matchers"]:
                if kind == "any":
                    return True
                if kind == "net" and ip.version == value.version and ip in value:
                    return True
                if kind == "name" and value in names:
                    return True
                if kind == "suffix" and any(n.endswith(value) for n in names):
                    return True
        return False

    def check(self, connection):
        """Match, and on a miss re-resolve names (at most once a minute) and try again."""
        self.refresh()
        if self.allows(connection):
            return True
        self.refresh(min_interval=RESOLVE_ON_MISS_EVERY)
        return self.allows(connection)


def iso(timestamp):
    """Format a Unix time as UTC ISO 8601."""
    return datetime.datetime.fromtimestamp(timestamp, datetime.timezone.utc).isoformat()


def notify(message, url, token):
    """Send one report to Gotify; the token goes in a header, never in the URL."""
    body = json.dumps(
        {"title": message["title"], "message": message["message"], "priority": 6}
    ).encode()
    req = request.Request(
        url.rstrip("/") + "/message",
        body,
        {"Content-Type": "application/json", "X-Gotify-Key": token},
    )
    with request.urlopen(req, timeout=15) as response:
        response.read()


class Watcher:
    """Tail Falco's output, keep the learned baseline and report new destinations."""

    def __init__(self, config, allowlist, send=None, now=time.time):
        """Load state; `send` delivers a Gotify message and may raise OSError."""
        self.config = config
        self.allowlist = allowlist
        self.send = send
        self.now = now
        self.state_file = Path(config["stateFile"])
        self.events_file = Path(config["eventsFile"])
        self.state: dict[str, Any] = {"cursor": {}, "learned": {}, "alerted": {}, "pending": []}
        if self.state_file.exists():
            self.state.update(json.loads(self.state_file.read_text()))
        self.dirty = False
        self.last_save = 0.0

    @property
    def enforcing(self):
        """True in enforce mode."""
        return self.config["mode"] == "enforce"

    def handle(self, connection):
        """Learn a new pair and, when enforcing, report it once a day."""
        if self.allowlist.check(connection):
            return
        now = self.now()
        learned = self.state["learned"].setdefault(connection.image, {})
        seen = learned.get(connection.destination)
        if seen is None:
            learned[connection.destination] = {
                "first": now,
                "last": now,
                "count": 1,
                "name": connection.server_name,
                "container": connection.container,
            }
            self.dirty = True
            if not self.enforcing:
                self.write_event("learned", connection, now)
                self.save()
        else:
            seen["last"] = now
            seen["count"] = seen.get("count", 0) + 1
            if connection.server_name and not seen.get("name"):
                seen["name"] = connection.server_name
            self.dirty = True
        if self.enforcing:
            self.report(connection, now)

    def report(self, connection, now):
        """Write a new-destination event and queue a Gotify message, once a day per pair."""
        key = connection.image + " " + connection.destination
        last = self.state["alerted"].get(key)
        if last is not None and now - last < DAY:
            return
        self.state["alerted"][key] = now
        self.write_event("new_destination", connection, now)
        name = f" ({connection.server_name})" if connection.server_name else ""
        message = {
            "title": f"Egress: new destination on {self.config['hostname']}",
            "message": (
                f"{connection.image} (container {connection.container or '?'}, "
                f"process {connection.process or '?'})\n"
                f"-> {connection.destination}{name}\n{iso(now)}\n"
                "Not in the egress allowlist. Allow it, or find out why it connects."
            ),
        }
        pending = self.state["pending"]
        pending.append(message)
        del pending[:-MAX_PENDING]
        self.save()
        self.deliver()

    def deliver(self):
        """Send queued Gotify messages; keep the rest for the next poll on failure."""
        pending = self.state["pending"]
        if self.send is None:
            pending.clear()
            return
        while pending:
            try:
                self.send(pending[0])
            except OSError:
                # Exception details can contain credentials or response bodies.
                print("Gotify delivery failed; retrying on the next poll", flush=True)
                return
            pending.pop(0)
            self.dirty = True

    def write_event(self, kind, connection, now):
        """Append one JSON line for Wazuh or a reader with jq; rotate at a size limit."""
        event = {
            "timestamp": iso(now),
            "egress_watch": kind,
            "mode": self.config["mode"],
            "host": self.config["hostname"],
            "image": connection.image,
            "container": connection.container,
            "process": connection.process,
            "dest_ip": connection.ip,
            "dest_port": connection.port,
            "proto": connection.proto,
            "server_name": connection.server_name,
        }
        limit = self.config.get("eventsMaxBytes", 10 * 1024 * 1024)
        if self.events_file.exists() and self.events_file.stat().st_size >= limit:
            self.events_file.replace(self.events_file.with_name(self.events_file.name + ".1"))
        with self.events_file.open("a") as output:
            output.write(json.dumps(event, sort_keys=True) + "\n")
        self.events_file.chmod(0o644)

    def process(self, log):
        """Read complete new lines from Falco's file, resuming at the saved cursor.

        Falco appends and never rotates its file, so this truncates it once read past
        `truncateBytes`. A line written between the read and the truncate is lost; the
        same connect recurs, so the baseline still sees the pair.
        """
        cursor = self.state["cursor"]
        if not log.exists():
            return
        with log.open("rb") as source:
            stat = os.fstat(source.fileno())
            offset = cursor.get("offset", 0) if cursor.get("inode") == stat.st_ino else 0
            source.seek(offset if offset <= stat.st_size else 0)
            while line := source.readline():
                if not line.endswith(b"\n"):
                    break
                # Advance first: a state save inside handle() then resumes after this
                # line's predecessor at worst, and learning a pair twice is harmless.
                self.state["cursor"] = {"inode": stat.st_ino, "offset": source.tell()}
                self.dirty = True
                connection = parse_event(line)
                if connection is not None:
                    self.handle(connection)
        cursor = self.state["cursor"]
        if cursor.get("offset", 0) >= self.config.get("truncateBytes", 64 * 1024 * 1024):
            os.truncate(log, 0)
            self.state["cursor"] = {"inode": cursor["inode"], "offset": 0}
            self.dirty = True

    def save(self, force=False):
        """Write state atomically: at once for a new pair, otherwise every SAVE_EVERY."""
        now = self.now()
        if not force and not self.dirty:
            return
        alerted = self.state["alerted"]
        for key, when in list(alerted.items()):
            if now - when >= DAY:
                del alerted[key]
        temporary = self.state_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.state, sort_keys=True))
        temporary.replace(self.state_file)
        self.dirty = False
        self.last_save = now

    def poll(self):
        """One pass: read new events, retry deliveries, checkpoint."""
        self.process(Path(self.config["falcoLog"]))
        self.deliver()
        if self.dirty and self.now() - self.last_save >= SAVE_EVERY:
            self.save()


def toml_string(value):
    """Quote a value as a TOML basic string."""
    return json.dumps(value)


def export(state, allowlist, hostname):
    """Render learned pairs that the allowlist does not cover as `[[allow]]` tables."""
    lines = [
        f"# Learned on {hostname}. Review each entry before you commit it: widen stable",
        "# services to a name or CIDR, and drop anything you cannot explain.",
    ]
    for image in sorted(state.get("learned", {})):
        groups = {}
        for key, seen in state["learned"][image].items():
            ip, port, proto = parse_destination_key(key)
            connection = Connection(image, "", ip, port, proto, seen.get("name", ""))
            if allowlist.allows(connection):
                continue
            groups.setdefault((port, proto), []).append((ip, seen))
        for (port, proto), destinations in sorted(groups.items()):
            lines += ["", "[[allow]]", f"image = {toml_string(image)}"]
            lines += [f"ports = [{port}]", f"proto = {toml_string(proto)}", "dest = ["]
            for ip, seen in sorted(destinations):
                detail = f"{seen.get('count', 1)} connects, last {iso(seen['last'])[:10]}"
                if seen.get("name"):
                    detail = seen["name"] + ", " + detail
                lines.append(f"  {toml_string(ip)},  # {detail}")
            lines.append("]")
    return "\n".join(lines) + "\n"


def load_config(path):
    """Read the generated settings and check the mode."""
    config = json.loads(Path(path).read_text())
    if config.get("mode") not in {"learn", "enforce"}:
        raise ValueError("mode must be learn or enforce")
    return config


def gotify_sender(config):
    """Build the Gotify sender for enforce mode, or None when no token is configured."""
    token_file = config.get("gotifyTokenFile")
    if config["mode"] != "enforce" or not token_file or not config.get("gotifyUrl"):
        return None
    path = Path(token_file)
    if not path.exists():
        print("No Gotify token file; reporting to the events file only", flush=True)
        return None
    token = path.read_text().strip()
    if not token:
        raise ValueError("Gotify token file is empty")
    return lambda message: notify(message, config["gotifyUrl"], token)


def run(config):
    """Poll Falco's file every two seconds until stopped."""
    allowlist = Allowlist.load(config["allowlists"])
    watcher = Watcher(config, allowlist, send=gotify_sender(config))
    print(
        f"egress-watch: {config['mode']} mode, {len(allowlist.entries)} allowlist entries",
        flush=True,
    )
    try:
        while True:
            try:
                watcher.poll()
            except (OSError, ValueError) as error:
                print(f"egress-watch: poll failed ({type(error).__name__}); retrying", flush=True)
            time.sleep(2)
    finally:
        watcher.save(force=True)


def main(argv=None):
    """Dispatch the run and export commands."""
    parser = argparse.ArgumentParser(description="Learn or enforce container egress.")
    parser.add_argument("command", choices=["run", "export"])
    parser.add_argument("config", help="generated settings JSON")
    args = parser.parse_args(argv)
    config = load_config(args.config)
    if args.command == "run":
        run(config)
        return 0
    state_file = Path(config["stateFile"])
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    allowlist = Allowlist.load(config["allowlists"])
    allowlist.refresh(min_interval=0)
    sys.stdout.write(export(state, allowlist, config["hostname"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
