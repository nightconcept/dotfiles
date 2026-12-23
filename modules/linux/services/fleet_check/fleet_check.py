#!/usr/bin/env python3
"""Daily fleet check: probe each host, then post one short report to Gotify.

Every line comes from a fixed rule below, so the same fleet state always gives
the same report. Runbook: docs/fleet-check.md.
"""

import argparse
import concurrent.futures
import datetime
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# Hosts reached over SSH, in report order: (name, SSH target). None runs locally.
SSH_HOSTS = (
    ("terra", None),
    ("barrett", "barrett"),
    ("rinoa", "rinoa"),
    ("vincent", "vincent"),
    ("aerith", "aerith"),
    ("tidus", "tidus"),
    ("cloud", "cloud"),
    # Proxmox hypervisor: not in DNS, and it filters ICMP, so SSH is the health check.
    ("locke", "root@192.168.1.188"),
)
# Hosts checked by ping only: (name, address).
PING_HOSTS = (("mog", "mog"), ("valefor", "192.168.1.119"))
# locke's VMs that are stopped on purpose.
EXPECTED_STOPPED_VMS = {"garnet"}
TITAN_MOUNT = "/mnt/titan"

DISK_LIMIT = 85
REBUILD_MAX_DAYS = 14
SSH = (
    "ssh",
    "-o",
    "BatchMode=yes",
    "-o",
    "ConnectTimeout=8",
    "-o",
    "StrictHostKeyChecking=accept-new",
)

# Runs on each host through `bash -s`, so the remote login shell (fish on some
# hosts) never parses it. Prints one key=value per line.
PROBE = r"""
. /etc/os-release; echo "os=$PRETTY_NAME"
if command -v apt-get >/dev/null; then
  echo "security=$(apt list --upgradable 2>/dev/null | grep -c -- -security)"
  dpkg -s unattended-upgrades >/dev/null 2>&1 && echo "unattended=yes" || echo "unattended=no"
else
  echo "rebuilt=$(stat -c %Y /run/current-system)"
fi
df -P -x tmpfs -x devtmpfs -x efivarfs -x overlay -x squashfs -x cifs -x smb3 -x nfs -x nfs4 \
  -x fuse.sshfs 2>/dev/null | awk 'NR>1 {gsub(/%/, "", $5); print "disk=" $5 " " $6}'
if command -v qm >/dev/null; then qm list 2>/dev/null | awk 'NR>1 {print "vm=" $2 " " $3}'; fi
"""

BARRETT_PROBE = r"""
echo "vpn=$(nordvpn status 2>&1 | grep -m1 '^Status:' | cut -d' ' -f2-)"
echo "vpn_server=$(nordvpn status 2>&1 | grep -m1 '^Hostname:' | awk '{print $2}')"
echo "qbittorrent=$(systemctl is-active qbittorrent)"
echo "torrents=$(curl -s -k --max-time 10 http://localhost:8112/api/v2/torrents/info)"
"""

PWN_URL = "https://pwn.watch"
# Software the fleet runs. An incident counts when one of its tags is a name here,
# or its product names one. Language and incident-type tags (python, rce) are left
# out: they match software we don't run.
FLEET_SOFTWARE = (
    "linux kernel",
    "nixos",
    "nix",
    "debian",
    "ubuntu",
    "proxmox",
    "openssh",
    "docker",
    "node.js",
    "nodejs",
    "postgres",
    "postgresql",
    "valkey",
    "redis",
    "traefik",
    "crowdsec",
    "forgejo",
    "headscale",
    "tailscale",
    "vaultwarden",
    "searxng",
    "portainer",
    "jellyfin",
    "sonarr",
    "radarr",
    "prowlarr",
    "seerr",
    "audiobookshelf",
    "calibre",
    "watchtower",
    "flaresolverr",
    "qbittorrent",
    "nordvpn",
    "gotify",
    "grafana",
    "loki",
    "pi-hole",
    "pihole",
    "unifi",
    "cloudflared",
    "trivy",
    "llama.cpp",
    "uptime kuma",
)
PWN_MAX_ITEMS = 5


def run(argv, stdin=None, timeout=90):
    """Run a command and return (exit code, stdout). A timeout counts as failure."""
    try:
        done = subprocess.run(
            argv, input=stdin, capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return done.returncode, done.stdout


def probe(target, script):
    """Run a probe script on a host (or locally) and parse its key=value lines.

    Returns None when the host can't be reached.
    """
    argv = ["bash", "-s"] if target is None else [*SSH, target, "bash -s"]
    code, out = run(argv, stdin=script)
    if code == 255 or (code != 0 and not out):
        return None
    facts = {}
    for line in out.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            facts.setdefault(key, []).append(value.strip())
    return facts


def ping(address):
    """Return True when the address answers one ping."""
    return run(["ping", "-c1", "-W3", address], timeout=10)[0] == 0


def os_name(facts):
    """Return the OS name without NixOS's release codename."""
    return re.sub(r"\s*\(.*\)$", "", facts.get("os", ["unknown OS"])[0])


def fullest_disk(facts):
    """Return (percent, mount) for the fullest local disk, or None."""
    disks = []
    for entry in facts.get("disk", []):
        pct, _, mount = entry.partition(" ")
        if pct.isdigit():
            disks.append((int(pct), mount))
    return max(disks) if disks else None


def check_host(name, facts, now, issues):
    """Return the host's report line and add any issues it has."""
    if facts is None:
        issues.append(f"{name}: can't connect over SSH.")
        return f"{name}: can't connect"
    parts = [os_name(facts)]
    if "security" in facts:
        count = int(facts["security"][0] or 0)
        parts.append(f"{count} security update{'' if count == 1 else 's'}")
        if facts.get("unattended") == ["no"]:
            issues.append(
                f"{name}: unattended-upgrades isn't installed, so security "
                f"updates don't install on their own ({count} waiting)."
            )
    if "rebuilt" in facts and facts["rebuilt"][0].isdigit():
        rebuilt = datetime.datetime.fromtimestamp(int(facts["rebuilt"][0]))
        parts.append(f"rebuilt {rebuilt:%-d %b}")
        age = (now - rebuilt).days
        if age > REBUILD_MAX_DAYS:
            issues.append(f"{name}: last rebuilt {age} days ago.")
    vms = [vm.split() for vm in facts.get("vm", [])]
    if vms:
        running = sum(1 for vm in vms if vm[-1] == "running")
        parts.append(f"{running} of {len(vms)} VMs running")
        for vm in vms:
            if vm[-1] != "running" and vm[0] not in EXPECTED_STOPPED_VMS:
                issues.append(f"{name}: VM {vm[0]} is {vm[-1]}.")
    disk = fullest_disk(facts)
    if disk:
        pct, mount = disk
        parts.append(f"disk {pct}%")
        if pct >= DISK_LIMIT:
            issues.append(f"{name}: {mount} is {pct}% full.")
    return f"{name}: " + ", ".join(parts)


def check_barrett(facts, issues):
    """Return the Barrett services line and add any issues."""
    if facts is None:
        return None
    first = lambda key: facts.get(key, [""])[0]  # noqa: E731
    parts = []
    if first("vpn") == "Connected":
        parts.append(f"NordVPN connected ({first('vpn_server') or 'unknown server'})")
    else:
        parts.append("NordVPN not connected")
        issues.append(f"barrett: NordVPN isn't connected (status: {first('vpn') or 'none'}).")
    if first("qbittorrent") == "active":
        parts.append("qBittorrent running")
    else:
        issues.append(f"barrett: qBittorrent is {first('qbittorrent') or 'not running'}.")
        parts.append("qBittorrent stopped")
    try:
        torrents = json.loads(first("torrents"))
    except ValueError:
        issues.append("barrett: can't read the torrent list from qBittorrent.")
        return "Barrett: " + ", ".join(parts)
    stalled = [t.get("name", "?") for t in torrents if t.get("state") == "stalledDL"]
    parts.append(f"{len(torrents)} torrents, {len(stalled) or 'none'} stalled")
    for name in stalled[:5]:
        issues.append(f"barrett: torrent stalled: {name[:70]}")
    return "Barrett: " + ", ".join(parts)


def titan_usage():
    """Return how full the titan share is, as a percent, or None."""
    code, out = run(["df", "-P", TITAN_MOUNT], timeout=20)
    rows = out.splitlines()
    if code != 0 or len(rows) < 2:
        return None
    return int(rows[1].split()[4].rstrip("%"))


def fetch_json(url, etag=None):
    """GET a JSON URL. Returns (status, etag, data)."""
    request = urllib.request.Request(url, headers={"User-Agent": "fleet-check/1.0"})
    if etag:
        request.add_header("If-None-Match", etag)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.headers.get("ETag"), json.load(response)
    except urllib.error.HTTPError as err:
        return err.code, etag, None
    except (OSError, ValueError):
        return 0, None, None


def fleet_relevant(tags, product):
    """Return True when an incident's tags or product name software the fleet runs."""
    for name in FLEET_SOFTWARE:
        if name in tags or re.search(rf"(^|[^a-z]){re.escape(name)}([^a-z]|$)", product):
            return True
    return False


def check_pwn(state_dir):
    """Return (line, notices) for new fleet-relevant pwn.watch incidents."""
    etag_file, seen_file = state_dir / "pwn-etag", state_dir / "pwn-last-seen"
    etag = etag_file.read_text().strip() if etag_file.exists() else None
    status, new_etag, data = fetch_json(f"{PWN_URL}/changes.json", etag)
    if status == 304:
        return "pwn.watch: nothing new for the fleet.", []
    if status != 200 or not isinstance(data, dict):
        return f"pwn.watch: couldn't check (HTTP {status or 'no response'}).", []

    def stamp(change):
        value = change.get("updatedAt") or change.get("date") or ""
        return value if re.match(r"^\d{4}-\d{2}-\d{2}", value) else ""

    changes = data.get("changes", [])
    default_seen = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()
    seen = seen_file.read_text().strip() if seen_file.exists() else default_seen
    notices, titles = [], set()
    for change in [c for c in changes if stamp(c) > seen][:25]:
        slug = change.get("incident")
        detail = fetch_json(f"{PWN_URL}/i/{slug}.json")[2] if slug else None
        tags = {t.lower() for t in change.get("tags", [])}
        tags |= {t.lower() for t in (detail or {}).get("tags", [])}
        product = ((detail or {}).get("product") or "").lower()
        title = change.get("incidentTitle") or slug or "untitled incident"
        if fleet_relevant(tags, product) and title not in titles:
            titles.add(title)
            severity = change.get("severity") or "unrated"
            notices.append(f"pwn.watch, {severity}: {title}. {PWN_URL}/i/{slug}")
    state_dir.mkdir(parents=True, exist_ok=True)
    if new_etag:
        etag_file.write_text(new_etag)
    seen_file.write_text(max((stamp(c) for c in changes), default=seen) or seen)
    if not notices:
        return "pwn.watch: nothing new for the fleet.", []
    extra = len(notices) - PWN_MAX_ITEMS
    if extra > 0:
        notices = notices[:PWN_MAX_ITEMS] + [f"pwn.watch: {extra} more at {PWN_URL}"]
    return None, notices


def build_report(state_dir):
    """Probe the fleet and return (title, body, issue count)."""
    now = datetime.datetime.now()
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        host_jobs = {name: pool.submit(probe, target, PROBE) for name, target in SSH_HOSTS}
        ping_jobs = {name: pool.submit(ping, addr) for name, addr in PING_HOSTS}
        barrett_job = pool.submit(probe, "barrett", BARRETT_PROBE)
        titan_job = pool.submit(titan_usage)
        pwn_job = pool.submit(check_pwn, state_dir)

    issues, hosts = [], []
    for name, _ in SSH_HOSTS:
        hosts.append(check_host(name, host_jobs[name].result(), now, issues))
    titan = titan_job.result()
    for name, _ in PING_HOSTS:
        if not ping_jobs[name].result():
            issues.append(f"{name}: doesn't answer ping.")
            hosts.append(f"{name}: doesn't answer")
        elif name == "mog" and titan is not None:
            hosts.append(f"mog: up, titan {titan}% full")
            if titan >= DISK_LIMIT:
                issues.append(f"mog: the titan share is {titan}% full.")
        else:
            hosts.append(f"{name}: up")

    services = [check_barrett(barrett_job.result(), issues)]
    pwn_line, notices = pwn_job.result()
    services.append(pwn_line)
    issues += notices

    count = len(issues)
    title = (
        "Fleet check: all clear"
        if not count
        else (f"Fleet check: {count} issue{'' if count == 1 else 's'}")
    )
    lines = [f"{now:%a %-d %b, %H:%M}", ""]
    if issues:
        lines += ["Needs attention", *(f"- {issue}" for issue in issues), ""]
    lines += ["Hosts", *hosts, "", *(line for line in services if line)]
    return title, "\n".join(lines), count


def send_gotify(url, token, title, message, priority):
    """Post one Gotify message. The token goes in a header to keep it out of logs."""
    data = urllib.parse.urlencode({"title": title, "message": message, "priority": priority})
    request = urllib.request.Request(
        f"{url}/message", data=data.encode(), headers={"X-Gotify-Key": token}
    )
    with urllib.request.urlopen(request, timeout=10):
        pass


def main():
    """Build the report, then print it or post it to Gotify."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gotify-url", default="http://192.168.1.185:8070")
    parser.add_argument(
        "--token-file", type=Path, help="Gotify app token. Defaults to the systemd credential."
    )
    parser.add_argument(
        "--state-dir",
        type=Path,
        default=Path(os.environ.get("STATE_DIRECTORY", "~/.local/state/fleet-check")).expanduser(),
    )
    parser.add_argument(
        "--print",
        action="store_true",
        dest="print_only",
        help="Print the report instead of sending it.",
    )
    args = parser.parse_args()

    title, body, count = build_report(args.state_dir)
    print(f"{title}\n{body}")
    if args.print_only:
        return
    token_file = args.token_file or Path(
        os.environ.get("CREDENTIALS_DIRECTORY", "/nonexistent"), "gotify"
    )
    if not token_file.is_file():
        sys.exit(
            f"Can't send the report: no Gotify token at {token_file}. See docs/fleet-check.md."
        )
    send_gotify(args.gotify_url, token_file.read_text().strip(), title, body, 6 if count else 3)


if __name__ == "__main__":
    main()
