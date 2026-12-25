"""Finds titles in Bazarr and downloads their English subtitles on request.

Bazarr on this host never downloads by itself (see configure.py). This is the
way to ask for subtitles, for a person or an agent.
"""

import argparse
import json
import pathlib
import sys
import time
import urllib.parse
import urllib.request

import yaml

LANGUAGE = "en"
JOB_TIMEOUT_SECONDS = 600


class Bazarr:
    """One Bazarr instance's API."""

    def __init__(self, url: str, config: str):
        """Reads the API key from config.yaml."""
        self.url = url
        settings = yaml.safe_load(pathlib.Path(config).read_text())
        self.api_key = settings["auth"]["apikey"]

    def call(self, path: str, method: str = "GET", **params):
        """Sends a request and returns the reply's data field."""
        query = urllib.parse.urlencode(params, doseq=True)
        request = urllib.request.Request(
            f"{self.url}/api/{path}?{query}",
            method=method,
            headers={"X-API-KEY": self.api_key},
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            body = response.read()
        return json.loads(body)["data"] if body else None

    def wait_for_searches(self) -> None:
        """Waits until Bazarr has no requested search left to run."""
        deadline = time.monotonic() + JOB_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            time.sleep(1)
            if not any(
                job["status"] in ("pending", "running") and job["job_name"].startswith("Searching")
                for job in self.call("system/jobs")
            ):
                return
        raise SystemExit("Timed out waiting for Bazarr's search to finish")


def has_language(item: dict) -> bool:
    """Returns whether a full (not forced) English track or file exists."""
    return any(
        subtitle["code2"] == LANGUAGE and not subtitle["forced"] for subtitle in item["subtitles"]
    )


def episode_label(episode: dict) -> str:
    """Returns a name such as S01E02 Pilot."""
    return f"S{episode['season']:02}E{episode['episode']:02} {episode['title']}"


def find(bazarr: Bazarr, text: str) -> None:
    """Prints the titles that contain text, with the arguments to request them."""
    for kind, path, key in (
        ("show", "series", "sonarrSeriesId"),
        ("movie", "movies", "radarrId"),
    ):
        for item in bazarr.call(path, start=0, length=-1):
            if text.lower() in item["title"].lower():
                print(f"{kind} {item[key]}\t{item['title']} ({item['year']})")


def download(bazarr: Bazarr, path: str, ids: dict, reload) -> bool:
    """Requests one subtitle and returns whether the item has it afterwards."""
    bazarr.call(path, "PATCH", **ids, language=LANGUAGE, forced="False", hi="False")
    bazarr.wait_for_searches()
    return has_language(reload())


def get_movie(bazarr: Bazarr, movie_id: int, dry_run: bool) -> int:
    """Gets one movie's subtitles and returns the exit code."""

    def load() -> dict:
        movies = bazarr.call("movies", **{"radarrid[]": movie_id})
        if not movies:
            raise SystemExit(f"No movie with ID {movie_id}")
        return movies[0]

    movie = load()
    if has_language(movie):
        print(f"already has English\t{movie['title']}")
        return 0
    if dry_run:
        print(f"missing\t{movie['title']}")
        return 0
    found = download(bazarr, "movies/subtitles", {"radarrid": movie_id}, load)
    print(f"{'downloaded' if found else 'not found'}\t{movie['title']}")
    return 0 if found else 1


def get_show(bazarr: Bazarr, args: argparse.Namespace) -> int:
    """Gets a show's missing subtitles and returns the exit code."""
    episodes = bazarr.call("episodes", **{"seriesid[]": args.id})
    if not episodes:
        raise SystemExit(f"No show with ID {args.id}, or it has no episode files")
    missing = [
        episode
        for episode in sorted(episodes, key=lambda e: (e["season"], e["episode"]))
        if (args.season is None or episode["season"] == args.season)
        and (args.episode is None or episode["episode"] == args.episode)
        and not has_language(episode)
    ]
    print(f"{len(missing)} episode(s) without English subtitles")
    if args.dry_run:
        for episode in missing:
            print(f"missing\t{episode_label(episode)}")
        return 0

    failures = 0
    for episode in missing[: args.limit]:
        episode_id = episode["sonarrEpisodeId"]
        found = download(
            bazarr,
            "episodes/subtitles",
            {"seriesid": args.id, "episodeid": episode_id},
            lambda: bazarr.call("episodes", **{"episodeid[]": episode_id})[0],
        )
        failures += not found
        print(
            f"{'downloaded' if found else 'not found'}\t{episode_label(episode)}",
            flush=True,
        )
    if len(missing) > args.limit:
        print(f"Stopped at --limit {args.limit}; {len(missing) - args.limit} left")
    return 1 if failures else 0


def main() -> int:
    """Runs the command line and returns the exit code."""
    parser = argparse.ArgumentParser(prog="bazarr-get", description=__doc__)
    parser.add_argument("--url", required=True, help=argparse.SUPPRESS)
    parser.add_argument("--config", required=True, help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="command", required=True)
    finder = commands.add_parser("find", help="list matching titles and their IDs")
    finder.add_argument("text")
    movie = commands.add_parser("movie", help="get one movie's subtitles")
    show = commands.add_parser("show", help="get a show's missing subtitles")
    for command in (movie, show):
        command.add_argument("id", type=int, help="ID printed by find")
        command.add_argument("--dry-run", action="store_true", help="only list what is missing")
    show.add_argument("--season", type=int)
    show.add_argument("--episode", type=int)
    show.add_argument(
        "--limit",
        type=int,
        default=20,
        help="most episodes to request, to protect the daily quota (default: 20)",
    )
    args = parser.parse_args()

    bazarr = Bazarr(args.url, args.config)
    if args.command == "find":
        find(bazarr, args.text)
        return 0
    if args.command == "movie":
        return get_movie(bazarr, args.id, args.dry_run)
    return get_show(bazarr, args)


if __name__ == "__main__":
    sys.exit(main())
