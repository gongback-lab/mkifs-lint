"""Command line interface for mkifs-lint.

    python3 -m mkifs_lint <buildfile> [<buildfile> ...] [options]

Exit codes
    0  no error (warnings may still be present)
    1  at least one error, so mkifs would reject the buildfile
    2  the command line itself was wrong, or a file could not be read
    3  --strict was given and a warning was found
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import checks
from .parser import Buildfile, Severity, parse_buildfile
from .report import VERSION, render_json, render_text, severity_counts


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mkifs-lint",
        description="Check QNX mkifs buildfiles before mkifs runs, and show the image layout they produce.",
    )
    parser.add_argument("buildfiles", nargs="+", metavar="BUILDFILE", help="path to a .build file")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    parser.add_argument("--strict", action="store_true", help="treat warnings as errors")
    parser.add_argument("--no-layout", action="store_true", help="do not print the image layout")
    parser.add_argument("--max-layout", type=int, default=40, help="maximum layout lines to print (default 40)")
    parser.add_argument("--version", action="version", version=f"mkifs-lint {VERSION}")
    return parser


def lint_file(path: Path) -> Buildfile:
    text = path.read_text(encoding="utf-8", errors="replace")
    buildfile = parse_buildfile(str(path), text)
    buildfile.diagnostics = checks.check(buildfile)
    return buildfile


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    buildfiles: list[Buildfile] = []
    for raw in args.buildfiles:
        path = Path(raw)
        if not path.is_file():
            sys.stderr.write(f"mkifs-lint: cannot read {raw}\n")
            return 2
        buildfiles.append(lint_file(path))

    if args.json:
        print(render_json(buildfiles))
    else:
        print(render_text(buildfiles, show_layout=not args.no_layout, max_layout=args.max_layout))

    counts = severity_counts(buildfiles)
    if counts["error"]:
        return 1
    if args.strict and counts["warning"]:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
