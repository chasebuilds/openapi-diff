"""Text, Markdown, JSON and SARIF 2.1.0 renderers."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

import yaml

from . import __version__
from .loader import Loc, unescape
from .model import DiffResult, Finding
from .rules import CATEGORIES, RULES, Severity

SEV_ORDER = [Severity.BREAKING, Severity.POTENTIALLY_BREAKING, Severity.NON_BREAKING]
SEV_LABEL = {Severity.BREAKING: "Breaking", Severity.POTENTIALLY_BREAKING: "Potentially breaking", Severity.NON_BREAKING: "Non-breaking"}


def _md(s) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


# ---------------------------------------------------------------- text
def render_text(r: DiffResult) -> str:
    c = r.counts()
    lines = [f"openapi-diff: {r.old.path} ({r.old.openapi}) -> {r.new.path} ({r.new.openapi})",
             f"{c['breaking']} breaking, {c['potentially-breaking']} potentially breaking, {c['non-breaking']} non-breaking, {c['waived']} waived", ""]
    for f in r.findings:
        tag = "WAIVED" if f.waived else f.severity.value.upper()
        lines.append(f"[{tag}] {f.rule}  {f.context}")
        lines.append(f"    {f.message}")
        if f.old:
            lines.append(f"    old: {f.old}")
        if f.new:
            lines.append(f"    new: {f.new}")
        if f.waived:
            lines.append(f"    waived: {f.waived}")
    for w in r.warnings:
        lines.append(f"warning: {w}")
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- markdown
def render_markdown(r: DiffResult) -> str:
    c = r.counts()
    out = [f"# API changelog: {_md(r.new.title or r.new.path)}", "",
           f"`{_md(r.old.path)}` ({r.old.version or '?'}, OpenAPI {r.old.openapi}) to "
           f"`{_md(r.new.path)}` ({r.new.version or '?'}, OpenAPI {r.new.openapi})", "",
           "| Breaking | Potentially breaking | Non-breaking | Waived |", "|---:|---:|---:|---:|",
           f"| {c['breaking']} | {c['potentially-breaking']} | {c['non-breaking']} | {c['waived']} |", ""]
    if not r.findings:
        out.append("No differences found.")
    for sev in SEV_ORDER:
        group = [f for f in r.active() if f.severity == sev]
        if not group:
            continue
        out += [f"## {SEV_LABEL[sev]} ({len(group)})", ""]
        current = None
        for f in group:
            if f.context != current:
                current = f.context
                out.append(f"### `{_md(f.context)}`")
                out.append("")
            loc = f.new or f.old
            out.append(f"- **{f.rule}**: {_md(f.message)} <sub>`{_md(loc)}`</sub>")
        out.append("")
    waived = [f for f in r.findings if f.waived]
    if waived:
        out += [f"## Waived ({len(waived)})", ""]
        out += [f"- **{f.rule}** `{_md(f.context)}`: {_md(f.message)} Reason: {_md(f.waived)}" for f in waived]
        out.append("")
    if r.warnings:
        out += ["## Warnings", ""] + [f"- {_md(w)}" for w in r.warnings] + [""]
    return "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------- json
def render_json(r: DiffResult) -> str:
    doc = {
        "tool": {"name": "openapi-diff", "version": __version__},
        "old": vars(r.old), "new": vars(r.new),
        "summary": r.counts(),
        "findings": [f.to_dict() for f in r.findings],
        "warnings": r.warnings,
    }
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------- sarif
@lru_cache(maxsize=64)
def _composed(file: str):
    try:
        return yaml.compose(Path(file).read_text(encoding="utf-8-sig"), Loader=yaml.SafeLoader)
    except (OSError, yaml.YAMLError, UnicodeDecodeError):
        return None


def pointer_line(file: str, pointer: str) -> int:
    """Best-effort 1-based line of a JSON pointer in a YAML or JSON file (deepest part found)."""
    node = _composed(file)
    if node is None:
        return 1
    line = node.start_mark.line + 1
    for raw in [t for t in pointer.split("/")[1:]] if pointer else []:
        token = unescape(raw)
        nxt = None
        if isinstance(node, yaml.MappingNode):
            for k, v in node.value:
                if isinstance(k, yaml.ScalarNode) and str(k.value) == token:
                    nxt, line = v, k.start_mark.line + 1
                    break
        elif isinstance(node, yaml.SequenceNode) and token.isdigit() and int(token) < len(node.value):
            nxt = node.value[int(token)]
            line = nxt.start_mark.line + 1
        if nxt is None:
            break
        node = nxt
    return line


def _uri(file: str) -> str:
    try:
        rel = os.path.relpath(file)
    except ValueError:  # different drive on Windows
        return Path(file).as_uri()
    return Path(file).as_uri() if rel.startswith("..") else Path(rel).as_posix()


_LEVEL = {Severity.BREAKING: "error", Severity.POTENTIALLY_BREAKING: "warning", Severity.NON_BREAKING: "note"}


def _location(loc: Loc, shown: str) -> dict:
    return {
        "physicalLocation": {"artifactLocation": {"uri": _uri(loc.file)}, "region": {"startLine": pointer_line(loc.file, loc.pointer)}},
        "logicalLocations": [{"fullyQualifiedName": shown, "kind": "member"}],
    }


def render_sarif(r: DiffResult) -> str:
    rule_ids = list(RULES)
    rules = []
    for rid in rule_ids:
        rule = RULES[rid]
        sev = rule.request if rule.request.rank >= rule.response.rank else rule.response
        text = rule.why if not rule.directional else f"{rule.why} Request side: {rule.request.value}. Response side: {rule.response.value}."
        rules.append({
            "id": rid, "name": rid.replace("-", " ").title().replace(" ", ""),
            "shortDescription": {"text": rule.title}, "fullDescription": {"text": text},
            "defaultConfiguration": {"level": _LEVEL[sev]},
            "properties": {"category": rule.category, "requestSeverity": rule.request.value, "responseSeverity": rule.response.value},
        })
    results = []
    for f in r.findings:
        loc, shown = (f.new_loc, f.new) if f.new_loc else (f.old_loc, f.old)
        res = {
            "ruleId": f.rule, "ruleIndex": rule_ids.index(f.rule), "level": _LEVEL[f.severity],
            "message": {"text": f"{f.context}: {f.message}"},
            "partialFingerprints": {"openapiDiff/v1": f.fingerprint},
            "properties": {"severity": f.severity.value, "side": f.side, "context": f.context, "old": f.old, "new": f.new},
        }
        if loc is not None:
            res["locations"] = [_location(loc, shown)]
        if f.old_loc is not None and f.new_loc is not None:
            res["relatedLocations"] = [dict(id=1, message={"text": "old spec"}, **_location(f.old_loc, f.old))]
        if f.waived:
            res["suppressions"] = [{"kind": "external", "justification": f.waived}]
        results.append(res)
    doc = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "openapi-diff", "version": __version__, "rules": rules}},
            "results": results,
        }],
    }
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


# ---------------------------------------------------------------- rules catalog
def render_rules(fmt: str = "text") -> str:
    if fmt == "json":
        return json.dumps([{"id": r.id, "category": r.category, "title": r.title, "request": r.request.value,
                            "response": r.response.value, "why": r.why} for r in RULES.values()], indent=2) + "\n"
    if fmt == "markdown":
        out = []
        for cat in CATEGORIES:
            out += [f"### {cat}", "", "| Rule | What | Request side | Response side | Why |", "|---|---|---|---|---|"]
            for r in RULES.values():
                if r.category == cat:
                    out.append(f"| `{r.id}` | {_md(r.title)} | {r.request.value} | {r.response.value} | {_md(r.why)} |")
            out.append("")
        return "\n".join(out)
    width = max(len(r) for r in RULES)
    out = []
    for cat in CATEGORIES:
        out.append(f"{cat}:")
        for r in RULES.values():
            if r.category == cat:
                sev = r.request.value if not r.directional else f"request {r.request.value} / response {r.response.value}"
                out.append(f"  {r.id.ljust(width)}  {sev}")
                out.append(f"  {''.ljust(width)}  {r.title}. {r.why}")
        out.append("")
    return "\n".join(out)


def findings_by_category(findings: list[Finding]) -> dict[str, dict[str, int]]:
    out = {c: {s.value: 0 for s in SEV_ORDER} for c in CATEGORIES}
    for f in findings:
        if not f.waived:
            out[f.category][f.severity.value] += 1
    return out
