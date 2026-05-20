"""CLI entry points for nikon-browser-qt."""

from __future__ import annotations

import argparse
import sys


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Browse and select Nikon ND2 images.")
    parser.add_argument("paths", nargs="*", help="Optional files or folders to open.")
    parser.add_argument("--multiple", action="store_true", help="Enable multi-selection mode.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    from .nikon_browser_dialog import run_dialog_as_json

    return run_dialog_as_json(args.paths, multiple=args.multiple)


if __name__ == "__main__":
    raise SystemExit(main())
