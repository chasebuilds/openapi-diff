from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from .loader import Loc
from .rules import RULES, Severity


@dataclass
class Finding:
    rule: str
    severity: Severity
    side: str | None
    context: str
    message: str
    old: str | None
    new: str | None
    old_loc: Loc | None = field(default=None, repr=False, compare=False)
    new_loc: Loc | None = field(default=None, repr=False, compare=False)
    waived: str | None = None

    @property
    def category(self) -> str:
        return RULES[self.rule].category

    @property
    def fingerprint(self) -> str:
        raw = "|".join([self.rule, self.side or "", self.context, self.old or "", self.new or ""])
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def to_dict(self) -> dict:
        return {
            "id": self.rule,
            "severity": self.severity.value,
            "category": self.category,
            "side": self.side,
            "context": self.context,
            "message": self.message,
            "old": self.old,
            "new": self.new,
            "fingerprint": self.fingerprint,
            "waived": self.waived,
        }


@dataclass
class SpecInfo:
    path: str
    title: str
    version: str
    openapi: str
    operations: int


@dataclass
class DiffResult:
    old: SpecInfo
    new: SpecInfo
    findings: list[Finding]
    warnings: list[str] = field(default_factory=list)

    def active(self) -> list[Finding]:
        return [f for f in self.findings if not f.waived]

    def counts(self, include_waived: bool = False) -> dict[str, int]:
        out = {s.value: 0 for s in Severity}
        for f in self.findings if include_waived else self.active():
            out[f.severity.value] += 1
        out["waived"] = sum(1 for f in self.findings if f.waived)
        return out

    def worst(self) -> Severity | None:
        act = self.active()
        return max((f.severity for f in act), key=lambda s: s.rank) if act else None
