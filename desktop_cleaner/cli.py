import argparse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="desktop_cleaner")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan", help="scan and print the proposed plan; changes nothing")
    return parser


def main(argv: list[str] | None = None) -> int:
    build_parser().parse_args(argv)
    return 0
