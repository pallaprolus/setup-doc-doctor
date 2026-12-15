"""Command-line interface."""

import argparse
import math
from pathlib import Path
import sys

from . import __version__
from .parser import parse_markdown
from .runner import execute, write_reports


def positive_seconds(value: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive finite number of seconds") from exc
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be a positive finite number of seconds")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="setup-doc-doctor",
        description="Check explicitly tagged Markdown onboarding steps on Linux/macOS.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)
    check = subparsers.add_parser("check", help="plan or execute tagged setup steps")
    check.add_argument("document", help="Markdown path relative to --workspace, or absolute")
    check.add_argument("--workspace", default=".", help="source tree to copy (default: current directory)")
    check.add_argument("--output", default=".setup-doc-doctor", help="report directory relative to current directory")
    check.add_argument("--timeout", type=positive_seconds, default=120.0,
                       help="default per-step timeout in seconds (default: 120)")
    check.add_argument("--execute", action="store_true",
                       help="execute trusted commands in a temporary copy; without this flag only plan")
    args = parser.parse_args(argv)
    try:
        workspace = Path(args.workspace).resolve(strict=True)
        if not workspace.is_dir():
            raise ValueError("workspace must be a directory")
        requested = Path(args.document)
        document = (requested if requested.is_absolute() else workspace / requested).resolve(strict=True)
        try:
            relative = document.relative_to(workspace).as_posix()
        except ValueError as exc:
            raise ValueError("document must be inside the workspace") from exc
        if not document.is_file():
            raise ValueError("document must be a regular file")
        output = Path(args.output).resolve()
        if output == workspace:
            raise ValueError("output must be a separate directory, not the workspace root")
        steps = parse_markdown(document.read_text(encoding="utf-8"), source=relative)
        report = execute(steps, workspace, relative, output, args.timeout, run=args.execute)
        write_reports(report, output)
    except (ValueError, OSError, UnicodeError) as exc:
        print(f"setup-doc-doctor: {exc}", file=sys.stderr)
        return 2
    print(f"Setup-doc doctor: {report['status']} ({report['platform']})")
    for step in report["steps"]:
        print(f"  {step['status']:8} {relative}:{step['line']} [{step['id']}]")
    if report["first_failure"]:
        print(f"First failure: {report['first_failure']}")
    print(f"Reports: {output / 'report.json'} and {output / 'report.md'}")
    return 1 if report["status"] == "failed" else 0
