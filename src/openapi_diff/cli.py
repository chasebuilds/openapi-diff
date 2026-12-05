"""Command line: ``openapi-diff OLD NEW`` and ``openapi-diff rules``.

Exit codes: 0 no finding at or above --fail-on, 1 at least one, 2 usage or input error.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .diff import diff_specs
from .html_report import render_html
from .ignore import IgnoreFileError, apply_waivers, load_waivers
from .loader import Spec, SpecError
from .reports import render_json, render_markdown, render_rules, render_sarif, render_text
from .rules import Severity

RENDERERS = {"text": render_text, "markdown": render_markdown, "json": render_json, "sarif": render_sarif, "html": render_html}
FAIL_ON = {"breaking": 3, "potentially-breaking": 2, "non-breaking": 1, "never": 99}


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # argparse exits 2 already; keep the message short
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {message}\n")


def _diff_parser() -> argparse.ArgumentParser:
    p = _Parser(prog="openapi-diff", description="Detect breaking changes between two OpenAPI 3.0/3.1 specs (YAML or JSON).",
                epilog="Also: `openapi-diff rules` prints the rule catalog. Exit codes: 0 clean, 1 findings at or above --fail-on, 2 usage error.")
    p.add_argument("old", help="the old (baseline) spec")
    p.add_argument("new", help="the new (proposed) spec")
    p.add_argument("-f", "--format", choices=list(RENDERERS), default="text")
    p.add_argument("-o", "--output", help="write the report here instead of stdout")
    p.add_argument("--html", metavar="FILE", help="also write the HTML report to FILE")
    p.add_argument("--fail-on", choices=list(FAIL_ON), default="breaking", help="lowest severity that makes the exit code 1 (default: breaking)")
    p.add_argument("--ignore", metavar="TOML", help="waiver file (see README)")
    p.add_argument("--root", help="folder that file $refs may not leave (default: each spec's own folder)")
    p.add_argument("--version", action="version", version=f"openapi-diff {__version__}")
    return p


def _write(text: str, dest: str | None):
    if dest:
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if argv and argv[0] == "rules":
        rp = _Parser(prog="openapi-diff rules", description="Print the rule catalog.")
        rp.add_argument("-f", "--format", choices=["text", "markdown", "json"], default="text")
        a = rp.parse_args(argv[1:])
        sys.stdout.write(render_rules(a.format))
        return 0
    args = _diff_parser().parse_args(argv)
    try:
        old = Spec(args.old, args.root)
        new = Spec(args.new, args.root)
        result = diff_specs(old, new, args.old, args.new)
        if args.ignore:
            result.warnings += apply_waivers(result.findings, load_waivers(args.ignore))
        _write(RENDERERS[args.format](result), args.output)
        if args.html:
            _write(render_html(result), args.html)
    except (SpecError, IgnoreFileError) as exc:
        print(f"openapi-diff: error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"openapi-diff: error: {exc}", file=sys.stderr)
        return 2
    if args.format != "text" or args.output:
        for w in result.warnings:
            print(f"openapi-diff: warning: {w}", file=sys.stderr)
    threshold = FAIL_ON[args.fail_on]
    worst = result.worst()
    return 1 if worst is not None and Severity(worst).rank >= threshold else 0


if __name__ == "__main__":
    sys.exit(main())
