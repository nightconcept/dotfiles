"""Seeds Bazarr's settings so it downloads subtitles only when asked.

Two steps run around the container start:

  seed    Before the start: writes the enforced settings into config.yaml.
  finish  After the start: creates the default languages profile, which lives in
          Bazarr's database, then connects Sonarr and Radarr.

Bazarr has no switch for "never download by itself". Its hourly Sonarr sync
searches for new and changed episodes even when the scheduled searches are off.
The default profile therefore lists no languages: nothing is ever missing, so
nothing is searched, while an explicit request for a language still works.
"""

import argparse
import json
import os
import pathlib
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import yaml

# Bazarr's own value for "Manually" in its frequency lists.
NEVER_HOURS = 876000

PROFILE = {
    "profileId": 1,
    "name": "On demand",
    "cutoff": None,
    "items": [],
    "mustContain": [],
    "mustNotContain": [],
    "originalFormat": None,
    "tag": None,
}


def read_api_key(config_xml: str) -> str:
    """Returns the API key from an *arr config.xml."""
    text = pathlib.Path(config_xml).read_text(encoding="utf-8-sig")
    match = re.search(r"<ApiKey>([^<]+)</ApiKey>", text)
    if not match:
        raise SystemExit(f"No ApiKey in {config_xml}")
    return match.group(1)


def merge_settings(settings: dict, arrs: dict[str, dict]) -> dict:
    """Returns settings with the enforced values applied.

    Args:
        settings: The current content of config.yaml.
        arrs: Connection values (ip, port, apikey) by app: sonarr, radarr.
    """
    merged = {
        section: dict(values) if isinstance(values, dict) else values
        for section, values in settings.items()
    }
    general = merged.setdefault("general", {})
    general.setdefault("enabled_providers", ["opensubtitlescom"])
    general.update(
        auto_update=False,
        wanted_search_frequency=NEVER_HOURS,
        wanted_search_frequency_movie=NEVER_HOURS,
        upgrade_subs=False,
        upgrade_manual=False,
        upgrade_frequency=NEVER_HOURS,
        use_embedded_subs=True,
        serie_default_enabled=True,
        serie_default_profile=PROFILE["profileId"],
        movie_default_enabled=True,
        movie_default_profile=PROFILE["profileId"],
    )
    # finish turns these on, once the default profile exists.
    for app in ("sonarr", "radarr"):
        general.setdefault(f"use_{app}", False)
    for app, connection in arrs.items():
        merged.setdefault(app, {}).update(
            connection, base_url="/", ssl=False, defer_search_signalr=True
        )
    auth = merged.setdefault("auth", {})
    if not auth.get("apikey"):
        auth["apikey"] = secrets.token_hex(16)
    return merged


def seed(config: pathlib.Path, arrs: dict[str, dict]) -> None:
    """Writes the enforced settings into config.yaml."""
    current = yaml.safe_load(config.read_text()) if config.exists() else None
    config.parent.mkdir(parents=True, exist_ok=True)
    temporary = config.with_suffix(".seed")
    with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        yaml.safe_dump(merge_settings(current or {}, arrs), file)
    temporary.replace(config)


def call(url: str, api_key: str, form: list[tuple[str, str]] | None = None):
    """Sends a GET, or a form POST, and returns the decoded JSON body."""
    data = urllib.parse.urlencode(form).encode() if form else None
    request = urllib.request.Request(url, data, {"X-API-KEY": api_key})
    with urllib.request.urlopen(request, timeout=60) as response:
        body = response.read()
    return json.loads(body) if body else None


def finish(config: pathlib.Path, url: str, apps: list[str]) -> None:
    """Creates the default profile, then connects the *arr apps."""
    settings = yaml.safe_load(config.read_text())
    api_key = settings["auth"]["apikey"]
    for attempt in range(60):
        try:
            profiles = call(f"{url}/api/system/languages/profiles", api_key)
            break
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            if attempt == 59:
                raise
            time.sleep(2)

    settings_url = f"{url}/api/system/settings"
    if all(p["profileId"] != PROFILE["profileId"] for p in profiles):
        call(
            settings_url,
            api_key,
            [
                ("languages-enabled", "en"),
                ("languages-profiles", json.dumps([*profiles, PROFILE])),
            ],
        )
        print("Created the 'On demand' languages profile")

    missing = [app for app in apps if not settings["general"].get(f"use_{app}")]
    if missing:
        call(
            settings_url,
            api_key,
            [(f"settings-general-use_{app}", "true") for app in missing],
        )
        print(f"Connected {', '.join(missing)}")


def main() -> None:
    """Runs one step."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["seed", "finish"])
    parser.add_argument("--config", type=pathlib.Path, required=True)
    parser.add_argument("--url", help="Bazarr's address, for finish")
    parser.add_argument(
        "--arr",
        nargs=4,
        action="append",
        required=True,
        metavar=("APP", "HOST", "PORT", "CONFIG_XML"),
    )
    args = parser.parse_args()
    if args.step == "seed":
        arrs = {
            app: {"ip": host, "port": int(port), "apikey": read_api_key(xml)}
            for app, host, port, xml in args.arr
        }
        seed(args.config, arrs)
    else:
        finish(args.config, args.url, [arr[0] for arr in args.arr])


if __name__ == "__main__":
    sys.exit(main())
