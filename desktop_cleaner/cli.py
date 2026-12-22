import argparse
import os
import sys
from pathlib import Path

from desktop_cleaner.cleanup import pending
from desktop_cleaner.hashing import Cache
from desktop_cleaner.plan import PlacesError, make_plan
from desktop_cleaner.report import format_plan
from desktop_cleaner.settings import Settings


def default_data_folder() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "DesktopCleaner"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="desktop_cleaner")
    parser.add_argument("--data", type=Path, default=default_data_folder(), dest="window_data",
                        help="folder for the settings, journal and backups (default: %(default)s)")
    commands = parser.add_subparsers(dest="command", help="without a command the window opens")
    plan = commands.add_parser("plan", help="scan and print the proposed plan; changes nothing")
    plan.add_argument("--data", type=Path, default=default_data_folder(),
                      help="folder for the cache and settings (default: %(default)s)")
    plan.add_argument("--settings", type=Path, help="settings file (default: in the data folder)")
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    if arguments.command is None:
        from desktop_cleaner.ui.app import run
        return run(arguments.window_data)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    settings_file = arguments.settings or arguments.data / "settings.json"
    try:
        settings = Settings.load(settings_file)
    except (OSError, ValueError, TypeError) as error:
        print(f"Can't read the settings in {settings_file}: {error}", file=sys.stderr)
        return 1
    if pending(arguments.data):
        print("The last cleanup was interrupted. Finish or undo it before a new scan",
              file=sys.stderr)
        return 1
    with Cache(arguments.data / "cache.db") as cache:
        try:
            plan = make_plan(settings, cache)
        except PlacesError as error:
            print(error, file=sys.stderr)
            return 1
    print(format_plan(plan, settings))
    return 0
