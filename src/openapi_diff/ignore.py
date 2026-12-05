"""Waivers: a TOML file that accepts known findings, each with a reason and an expiry date.

    [[waive]]
    rule = "property-removed"            # required, a rule id or "*"
    context = "GET /books*"              # optional glob on the operation, e.g. "GET /books/{}"
    pointer = "/components/schemas/Book/properties/isbn10*"   # optional glob, matched against old or new
    reason = "isbn10 was never populated; announced in the 2026-11 changelog"   # required
    expires = 2027-03-31                 # required; after this date the waiver stops applying

Expired waivers do not apply and produce a warning, so a waiver cannot silently outlive its reason.
"""

from __future__ import annotations

import datetime as dt
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from .model import Finding
from .rules import RULES


class IgnoreFileError(Exception):
    pass


@dataclass(frozen=True)
class Waiver:
    rule: str
    reason: str
    expires: dt.date
    context: str | None = None
    pointer: str | None = None

    def matches(self, f: Finding) -> bool:
        if self.rule != "*" and self.rule != f.rule:
            return False
        if self.context and not fnmatchcase(f.context, self.context):
            return False
        return not self.pointer or any(p and fnmatchcase(p, self.pointer) for p in (f.old, f.new))


def load_waivers(path: str | Path) -> list[Waiver]:
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise IgnoreFileError(f"{path}: {exc.strerror or exc}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise IgnoreFileError(f"{path}: invalid TOML: {exc}") from exc
    entries = data.get("waive", [])
    if not isinstance(entries, list):
        raise IgnoreFileError(f"{path}: 'waive' must be an array of tables ([[waive]])")
    out = []
    for i, e in enumerate(entries, 1):
        where = f"{path}: waiver #{i}"
        if not isinstance(e, dict):
            raise IgnoreFileError(f"{where}: must be a table")
        rule, reason, expires = e.get("rule"), e.get("reason"), e.get("expires")
        if not isinstance(rule, str) or (rule != "*" and rule not in RULES):
            raise IgnoreFileError(f"{where}: unknown rule {rule!r} (see `openapi-diff rules`)")
        if not isinstance(reason, str) or not reason.strip():
            raise IgnoreFileError(f"{where}: a non-empty reason is required")
        if isinstance(expires, str):
            try:
                expires = dt.date.fromisoformat(expires)
            except ValueError:
                expires = None
        if isinstance(expires, dt.datetime):
            expires = expires.date()
        if not isinstance(expires, dt.date):
            raise IgnoreFileError(f"{where}: expires must be a date like 2027-03-31")
        for k in ("context", "pointer"):
            if k in e and not isinstance(e[k], str):
                raise IgnoreFileError(f"{where}: {k} must be a string")
        unknown = set(e) - {"rule", "reason", "expires", "context", "pointer"}
        if unknown:
            raise IgnoreFileError(f"{where}: unknown keys {sorted(unknown)}")
        out.append(Waiver(rule, reason.strip(), expires, e.get("context"), e.get("pointer")))
    return out


def apply_waivers(findings: list[Finding], waivers: list[Waiver], today: dt.date | None = None) -> list[str]:
    """Mark matching findings as waived. Returns warnings (expired or unused waivers)."""
    today = today or dt.date.today()
    warnings, used = [], set()
    for w in waivers:
        if w.expires < today:
            warnings.append(f"waiver for {w.rule} expired on {w.expires.isoformat()} and was not applied: {w.reason}")
    live = [w for w in waivers if w.expires >= today]
    for f in findings:
        for w in live:
            if w.matches(f):
                f.waived = f"{w.reason} (until {w.expires.isoformat()})"
                used.add(w)
                break
    for w in live:
        if w not in used:
            warnings.append(f"waiver for {w.rule} matched no finding: {w.reason}")
    return warnings
