#!/usr/bin/env python3
"""Nightly scan of running container images against the central Trivy server.

Each run lists the running containers on this host, scans each image once in
Trivy client mode (the vulnerability database lives on the server on Vincent),
and compares the findings with the previous run kept in the state directory.
One Gotify message per host per night lists only what is new; nothing is sent
when nothing is new. Runbook: docs/docker.md, "Image scanning".

Rules:
- A finding is (CVE, package) per container. It is new when the container did
  not have it in the previous run.
- Containers that Watchtower updates (label com.centurylinklabs.watchtower.enable
  =true) get a low-priority "auto-update pending" line the first night. The
  finding is reported again, at full priority, if it is still there on the
  third night in a row.
- A fixable CRITICAL in a public container raises the message priority.
- Ignore entries come from ignore.nix (rendered to JSON). Each has a reason and
  an expiry date; expired entries stop applying and are reported once.

Standard library only, so the same file runs on NixOS and on Terra.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

WATCHTOWER_LABEL = "com.centurylinklabs.watchtower.enable"
SEVERITY_RANK = {"CRITICAL": 2, "HIGH": 1}
PRIORITY_PENDING = 2
PRIORITY_NORMAL = 5
PRIORITY_PUBLIC_CRITICAL = 8
DEFAULT_ESCALATE_NIGHTS = 3
MAX_MESSAGE_LINES = 40
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CVE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")


@dataclasses.dataclass(frozen=True)
class Container:
    """A running container and the image it runs."""

    name: str
    image: str
    image_id: str
    watchtower: bool


@dataclasses.dataclass(frozen=True)
class Finding:
    """One fixable vulnerability in one package."""

    cve: str
    pkg: str
    severity: str
    installed: str
    fixed: str
    score: float = 0.0

    @property
    def key(self) -> str:
        """Identity across runs: the CVE and the package it is in."""
        return f"{self.cve}|{self.pkg}"


@dataclasses.dataclass
class ContainerReport:
    """What one container contributes to tonight's message."""

    container: str
    new: list[Finding]
    pending: bool = False
    escalated: bool = False
    public: bool = False

    @property
    def priority(self) -> int:
        """Gotify priority for this line."""
        critical = any(f.severity == "CRITICAL" for f in self.new)
        if self.pending:
            return PRIORITY_PENDING
        if self.public and critical:
            return PRIORITY_PUBLIC_CRITICAL
        return PRIORITY_NORMAL


# --- Docker -------------------------------------------------------------------


def parse_container(inspect: dict) -> Container:
    """Builds a Container from one `docker inspect` object."""
    config = inspect.get("Config") or {}
    labels = config.get("Labels") or {}
    return Container(
        name=inspect["Name"].lstrip("/"),
        image=config.get("Image", ""),
        image_id=inspect["Image"],
        watchtower=str(labels.get(WATCHTOWER_LABEL, "")).lower() == "true",
    )


def list_containers(docker: str) -> list[Container]:
    """Returns the running containers on the local Docker daemon."""
    ids = _run([docker, "ps", "-q", "--no-trunc"]).split()
    if not ids:
        return []
    return [parse_container(item) for item in json.loads(_run([docker, "inspect", *ids]))]


def group_by_image(containers: list[Container]) -> dict[str, list[Container]]:
    """Groups containers by image ID, so each image is scanned once."""
    groups: dict[str, list[Container]] = {}
    for container in sorted(containers, key=lambda c: c.name):
        groups.setdefault(container.image_id, []).append(container)
    return groups


# --- Trivy --------------------------------------------------------------------


def parse_trivy(report: dict) -> list[Finding]:
    """Extracts fixable HIGH and CRITICAL findings from a Trivy JSON report."""
    findings: dict[str, Finding] = {}
    for result in report.get("Results") or []:
        for vuln in result.get("Vulnerabilities") or []:
            severity = vuln.get("Severity", "")
            fixed = vuln.get("FixedVersion") or ""
            if severity not in SEVERITY_RANK or not fixed:
                continue
            finding = Finding(
                cve=vuln["VulnerabilityID"],
                pkg=vuln.get("PkgName", ""),
                severity=severity,
                installed=vuln.get("InstalledVersion", ""),
                fixed=fixed,
                score=_cvss_score(vuln.get("CVSS") or {}),
            )
            findings.setdefault(finding.key, finding)
    return sorted(findings.values(), key=rank)


def _cvss_score(cvss: dict) -> float:
    scores = [
        float(source.get(field) or 0)
        for source in cvss.values()
        for field in ("V3Score", "V40Score", "V2Score")
    ]
    return max(scores, default=0.0)


def rank(finding: Finding) -> tuple:
    """Sort key: worst first (severity, then CVSS score), then by ID."""
    return (-SEVERITY_RANK.get(finding.severity, 0), -finding.score, finding.cve, finding.pkg)


def scan_image(
    trivy: str, image: str, server: str, ignore_file: Path, cache_dir: Path, env: dict
) -> dict:
    """Scans one local image in client mode. env carries TRIVY_TOKEN, kept off argv."""
    out = _run(
        [
            trivy,
            "image",
            "--server",
            server,
            "--image-src",
            "docker",
            "--scanners",
            "vuln",
            "--severity",
            "HIGH,CRITICAL",
            "--ignore-unfixed",
            "--ignorefile",
            str(ignore_file),
            "--cache-dir",
            str(cache_dir),
            "--format",
            "json",
            "--quiet",
            "--timeout",
            "20m",
            image,
        ],
        env=env,
    )
    return json.loads(out)


# --- Ignore list --------------------------------------------------------------


def validate_ignores(entries: dict) -> list[str]:
    """Returns problems with the ignore list (missing reason or bad expiry)."""
    problems = []
    for cve, entry in sorted(entries.items()):
        if not CVE_ID_RE.match(cve):
            problems.append(f"{cve}: not a vulnerability ID")
        if not str(entry.get("reason", "")).strip():
            problems.append(f"{cve}: no reason")
        if not DATE_RE.match(str(entry.get("expires", ""))):
            problems.append(f"{cve}: expires must be YYYY-MM-DD")
    return problems


def expired_ignores(entries: dict, today: dt.date) -> list[str]:
    """Returns IDs whose expiry date has passed (the entry no longer applies)."""
    return sorted(
        cve
        for cve, entry in entries.items()
        if DATE_RE.match(str(entry.get("expires", "")))
        and dt.date.fromisoformat(entry["expires"]) < today
    )


def render_trivyignore(entries: dict) -> str:
    """Renders ignore entries as a .trivyignore.yaml document.

    Strings are written as JSON strings, which are valid YAML double-quoted
    scalars. Trivy drops an entry by itself once expired_at has passed.
    """
    lines = ["# Generated from modules/nixos/services/image-scan/ignore.nix.", "vulnerabilities:"]
    for cve, entry in sorted(entries.items()):
        lines.append(f"  - id: {json.dumps(cve)}")
        lines.append(f"    statement: {json.dumps(str(entry['reason']))}")
        lines.append(f"    expired_at: {entry['expires']}")
        for field in ("paths", "purls"):
            values = entry.get(field) or []
            if values:
                lines.append(f"    {field}:")
                lines.extend(f"      - {json.dumps(v)}" for v in values)
    if len(lines) == 2:
        lines[-1] = "vulnerabilities: []"
    return "\n".join(lines) + "\n"


# --- Diff against the last run ------------------------------------------------


def diff(
    previous: dict,
    current: dict[str, list[Finding]],
    watchtower: set[str],
    public: set[str],
    escalate_nights: int = DEFAULT_ESCALATE_NIGHTS,
) -> tuple[list[ContainerReport], dict]:
    """Compares tonight's findings with the previous state.

    Args:
        previous: State from the last run: {"containers": {name: {key: record}}}.
        current: Tonight's findings per container. A container missing here
            (scan failed) keeps its previous record and reports nothing.
        watchtower: Containers that Watchtower updates.
        public: Containers reachable from the internet.
        escalate_nights: Nights a Watchtower finding must survive to escalate.

    Returns:
        The report lines (new and escalated findings per container) and the
        new state's container records.
    """
    prev_containers = previous.get("containers") or {}
    reports: list[ContainerReport] = []
    state: dict = {}
    for name in sorted(current):
        before = prev_containers.get(name) or {}
        records: dict = {}
        new: list[Finding] = []
        escalated: list[Finding] = []
        for finding in current[name]:
            old = before.get(finding.key)
            nights = (old or {}).get("nights", 0) + 1
            records[finding.key] = {
                "nights": nights,
                "severity": finding.severity,
                "fixed": finding.fixed,
            }
            if old is None:
                new.append(finding)
            elif name in watchtower and nights == escalate_nights:
                escalated.append(finding)
        state[name] = records
        is_public = name in public
        if new:
            reports.append(ContainerReport(name, new, pending=name in watchtower, public=is_public))
        if escalated:
            reports.append(ContainerReport(name, escalated, escalated=True, public=is_public))
    return reports, state


def format_line(report: ContainerReport, escalate_nights: int) -> str:
    """One message line: container, CVE count, top CVE and its fixed version."""
    top = min(report.new, key=rank)
    count = len(report.new)
    noun = "CVE" if count == 1 else "CVEs"
    critical = sum(1 for f in report.new if f.severity == "CRITICAL")
    line = (
        f"{report.container}: {count} {noun}"
        f"{f' ({critical} critical)' if critical else ''}; top {top.cve} ({top.severity}) "
        f"in {top.pkg} {top.installed}, fixed in {top.fixed}"
    )
    if report.pending:
        line += " [auto-update pending]"
    if report.escalated:
        line += f" [still there after {escalate_nights} nights of Watchtower]"
    if report.public and report.priority == PRIORITY_PUBLIC_CRITICAL:
        line = "PUBLIC " + line
    return line


def build_message(
    host: str,
    reports: list[ContainerReport],
    expired: list[str],
    failed: list[str],
    escalate_nights: int = DEFAULT_ESCALATE_NIGHTS,
) -> tuple[str, str, int] | None:
    """Returns (title, body, priority) for Gotify, or None when nothing is new."""
    if not reports and not expired and not failed:
        return None
    ordered = sorted(reports, key=lambda r: (-r.priority, r.container))
    lines = [format_line(r, escalate_nights) for r in ordered]
    lines += [f"ignore expired: {cve} (edit image-scan/ignore.nix)" for cve in expired]
    lines += [f"scan failed: {name}" for name in failed]
    if len(lines) > MAX_MESSAGE_LINES:
        extra = len(lines) - MAX_MESSAGE_LINES + 1
        lines = lines[: MAX_MESSAGE_LINES - 1] + [f"... and {extra} more (see the journal)"]
    priority = max([r.priority for r in reports] + [PRIORITY_NORMAL if expired or failed else 0])
    new = sum(len(r.new) for r in reports if not r.escalated)
    escalated = sum(len(r.new) for r in reports if r.escalated)
    parts = [f"{new} new"] * bool(new) + [f"{escalated} still unfixed"] * bool(escalated)
    title = f"{host}: {', '.join(parts)} image CVEs" if parts else f"{host}: image scan check"
    return title, "\n".join(lines), priority


# --- I/O ----------------------------------------------------------------------


def _run(cmd: list[str], env: dict | None = None) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True, env=env).stdout


def load_json(path: Path, default):
    """Reads a JSON file, or returns default when it is missing or broken."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def write_json(path: Path, data) -> None:
    """Writes JSON atomically."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
    tmp.replace(path)


def send_gotify(url: str, token: str, title: str, message: str, priority: int) -> None:
    """Posts one message to Gotify. The token goes in a header, not the URL."""
    data = urllib.parse.urlencode(
        {"title": title, "message": message, "priority": str(priority)}
    ).encode()
    request = urllib.request.Request(
        f"{url.rstrip('/')}/message", data=data, headers={"X-Gotify-Key": token}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        response.read()


def log(line: str) -> None:
    """One line to stdout; systemd puts it in the journal and Alloy ships it."""
    print(line, flush=True)


def main(argv: list[str] | None = None) -> int:
    """Runs one nightly scan."""
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    p.add_argument("--host", required=True)
    p.add_argument("--server", required=True, help="Trivy server URL")
    p.add_argument("--token-file", required=True, type=Path)
    p.add_argument("--state-dir", required=True, type=Path)
    p.add_argument("--ignore-json", required=True, type=Path)
    p.add_argument("--gotify-url", required=True)
    p.add_argument("--gotify-token-file", required=True, type=Path)
    p.add_argument("--public", default="", help="Comma-separated public container names")
    p.add_argument("--escalate-nights", type=int, default=DEFAULT_ESCALATE_NIGHTS)
    p.add_argument("--trivy", default="trivy")
    p.add_argument("--docker", default="docker")
    p.add_argument("--dry-run", action="store_true", help="Print the message; send nothing")
    args = p.parse_args(argv)

    state_dir: Path = args.state_dir
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "cache").mkdir(exist_ok=True)
    today = dt.date.today()

    ignores = load_json(args.ignore_json, {})
    problems = validate_ignores(ignores)
    for problem in problems:
        log(f"image-scan ignore-list error: {problem}")
    if problems:
        return 2
    ignore_file = state_dir / ".trivyignore.yaml"
    ignore_file.write_text(render_trivyignore(ignores))

    previous = load_json(state_dir / "state.json", {})
    expired = expired_ignores(ignores, today)
    for cve in expired:
        log(f"image-scan warning: ignore entry {cve} expired {ignores[cve]['expires']}")
    already_warned = set(previous.get("expired_warned") or [])
    new_expired = [cve for cve in expired if cve not in already_warned]

    env = dict(os.environ, TRIVY_TOKEN=args.token_file.read_text().strip())
    containers = list_containers(args.docker)
    current: dict[str, list[Finding]] = {}
    failed: list[str] = []
    for image_id, group in group_by_image(containers).items():
        names = [c.name for c in group]
        try:
            report = scan_image(
                args.trivy, image_id, args.server, ignore_file, state_dir / "cache", env
            )
        except (subprocess.CalledProcessError, ValueError) as err:
            detail = getattr(err, "stderr", "") or str(err)
            last = detail.strip().splitlines()[-1] if detail.strip() else ""
            log(f"image-scan error: image={group[0].image} containers={','.join(names)} {last}")
            failed.extend(names)
            continue
        findings = parse_trivy(report)
        for container in group:
            current[container.name] = findings
            critical = sum(1 for f in findings if f.severity == "CRITICAL")
            log(
                f"image-scan container={container.name} image={container.image} "
                f"critical={critical} high={len(findings) - critical}"
            )

    watchtower = {c.name for c in containers if c.watchtower}
    public = {name for name in args.public.split(",") if name}
    reports, records = diff(previous, current, watchtower, public, args.escalate_nights)
    # Keep the last good record of a container whose scan failed tonight.
    for name in failed:
        if name in (previous.get("containers") or {}):
            records[name] = previous["containers"][name]
    prev_failed = set(previous.get("failed") or [])
    new_failed = [name for name in failed if name not in prev_failed]

    total = sum(len(f) for f in current.values())
    new_count = sum(len(r.new) for r in reports if not r.escalated)
    log(
        f"image-scan summary host={args.host} containers={len(containers)} "
        f"images={len(group_by_image(containers))} "
        f"findings={total} new={new_count} "
        f"escalated={sum(len(r.new) for r in reports if r.escalated)} "
        f"failed={len(failed)} expired_ignores={len(expired)}"
    )

    write_json(
        state_dir / "last-report.json",
        {
            "host": args.host,
            "date": today.isoformat(),
            "containers": {
                name: [dataclasses.asdict(f) for f in findings]
                for name, findings in sorted(current.items())
            },
            "failed": failed,
        },
    )

    message = build_message(args.host, reports, new_expired, new_failed, args.escalate_nights)
    if message and args.dry_run:
        print(f"[dry run] priority {message[2]}: {message[0]}\n{message[1]}")
    elif message:
        token = args.gotify_token_file.read_text().strip()
        send_gotify(args.gotify_url, token, *message)

    write_json(
        state_dir / "state.json",
        {
            "containers": records,
            "expired_warned": sorted(set(expired)),
            "failed": failed,
            "last_run": today.isoformat(),
        },
    )
    return 1 if failed and not current else 0


if __name__ == "__main__":
    sys.exit(main())
