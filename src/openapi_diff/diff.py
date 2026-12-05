"""The diff engine: walk two specs side by side and emit findings from the rule catalog."""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .loader import Loc, Spec
from .model import DiffResult, Finding, SpecInfo
from .rules import RULES

METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
IGNORED_HEADERS = {"accept", "content-type", "authorization"}
UPPER = ("maxLength", "maxItems", "maxProperties")
LOWER = ("minLength", "minItems", "minProperties")
MAX_DEPTH = 48


def _norm_path(p: str) -> str:
    return re.sub(r"\{[^}/]*\}", "{}", p.rstrip("/") or "/")


def _canon(v) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False)


def _as_schema(node) -> dict:
    if node is False:
        return {"type": []}
    return node if isinstance(node, dict) else {}


def _types(s: dict) -> set[str] | None:
    """Allowed JSON types, with 3.0 ``nullable`` folded in as ``null``. None means any type."""
    t = s.get("type")
    if t is None:
        return None
    out = {t} if isinstance(t, str) else {x for x in t if isinstance(x, str)} if isinstance(t, list) else set()
    if s.get("nullable") is True:
        out.add("null")
    return out


def _covers(big: set[str], small: set[str]) -> bool:
    return all(t in big or (t == "integer" and "number" in big) for t in small)


def _fmt_types(t: set[str] | None) -> str:
    return "any" if t is None else "|".join(sorted(t)) or "nothing"


def _enum(s: dict) -> list | None:
    if "const" in s:
        return [s["const"]]
    e = s.get("enum")
    return e if isinstance(e, list) else None


def _num(v) -> Decimal | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        return Decimal(str(v))
    except InvalidOperation:
        return None


def _bound(s: dict, lower: bool) -> tuple[Decimal, bool] | None:
    """(value, exclusive) for minimum/maximum, accepting 3.0 boolean and 3.1 numeric exclusive forms."""
    plain, excl_key = ("minimum", "exclusiveMinimum") if lower else ("maximum", "exclusiveMaximum")
    val, excl = _num(s.get(plain)), s.get(excl_key)
    cands = []
    if val is not None:
        cands.append((val, excl is True))
    if _num(excl) is not None:
        cands.append((_num(excl), True))
    if not cands:
        return None
    # The strictest bound wins.
    key = (lambda c: (c[0], c[1])) if lower else (lambda c: (-c[0], c[1]))
    return max(cands, key=key)


def _bound_tighter(old, new, lower: bool) -> bool:
    if lower:
        return new[0] > old[0] or (new[0] == old[0] and new[1] and not old[1])
    return new[0] < old[0] or (new[0] == old[0] and new[1] and not old[1])


def _bound_str(b, lower: bool) -> str:
    return ("> " if b[1] else ">= ") + str(b[0]) if lower else ("< " if b[1] else "<= ") + str(b[0])


class Differ:
    def __init__(self, old: Spec, new: Spec):
        self.o, self.n = old, new
        self.findings: list[Finding] = []

    # ------------------------------------------------------------ plumbing
    def emit(self, rule_id: str, side: str | None, ol: Loc | None, nl: Loc | None, ctx: str, msg: str):
        rule = RULES[rule_id]
        self.findings.append(Finding(rule_id, rule.severity(side), side, ctx, msg, self.o.display(ol), self.n.display(nl), ol, nl))

    def run(self) -> list[Finding]:
        self.servers()
        self.security_schemes()
        self.paths()
        seen, out = set(), []
        for f in self.findings:
            key = (f.rule, f.side, f.context, f.old, f.new, f.message)
            if key not in seen:
                seen.add(key)
                out.append(f)
        out.sort(key=lambda f: (-f.severity.rank, f.context, f.rule, f.old or "", f.new or ""))
        return out

    # ------------------------------------------------------------ servers
    def servers(self):
        def urls(spec: Spec):
            out = {}
            for i, s in enumerate(spec.data.get("servers") or []):
                if isinstance(s, dict) and isinstance(s.get("url"), str):
                    out.setdefault(s["url"].rstrip("/"), spec.root_loc.child("servers", i))
            return out

        o, n = urls(self.o), urls(self.n)
        for u in sorted(o.keys() - n.keys()):
            self.emit("server-removed", None, o[u], None, "servers", f"Server {u} was removed.")
        for u in sorted(n.keys() - o.keys()):
            self.emit("server-added", None, None, n[u], "servers", f"Server {u} was added.")

    # ------------------------------------------------------------ security
    def security_schemes(self):
        o, ol = self.o.get(self.o.data, self.o.root_loc, "components", "securitySchemes")
        n, nl = self.n.get(self.n.data, self.n.root_loc, "components", "securitySchemes")
        o, n = o if isinstance(o, dict) else {}, n if isinstance(n, dict) else {}
        ctx = "components.securitySchemes"
        for name in sorted(o.keys() - n.keys()):
            self.emit("security-scheme-removed", None, ol.child(name), None, ctx, f"Security scheme '{name}' was removed.")
        for name in sorted(n.keys() - o.keys()):
            self.emit("security-scheme-added", None, None, nl.child(name), ctx, f"Security scheme '{name}' was added.")
        for name in sorted(o.keys() & n.keys()):
            a, al = self.o.get(o, ol, name)
            b, bl = self.n.get(n, nl, name)
            a, b = _as_schema(a), _as_schema(b)
            changes = []
            for k in ("type", "in", "name", "scheme", "openIdConnectUrl"):
                va, vb = a.get(k), b.get(k)
                if k == "scheme":
                    va, vb = str(va or "").lower() or None, str(vb or "").lower() or None
                if va != vb:
                    changes.append(f"{k} {va!r} -> {vb!r}")
            fa, fb = a.get("flows") or {}, b.get("flows") or {}
            if isinstance(fa, dict) and isinstance(fb, dict):
                for flow in sorted(fa.keys()):
                    if flow not in fb:
                        changes.append(f"flow '{flow}' removed")
                        continue
                    x, y = fa[flow] or {}, fb[flow] or {}
                    for k in ("authorizationUrl", "tokenUrl"):
                        if x.get(k) != y.get(k):
                            changes.append(f"{flow}.{k} changed")
                    gone = sorted(set(x.get("scopes") or {}) - set(y.get("scopes") or {}))
                    if gone:
                        changes.append(f"{flow} scopes removed: {', '.join(gone)}")
            if changes:
                self.emit("security-scheme-changed", None, al, bl, ctx, f"Security scheme '{name}' changed: {'; '.join(changes)}.")

    @staticmethod
    def _alts(raw) -> list[dict[str, frozenset]] | None:
        if not isinstance(raw, list):
            return None
        out = []
        for alt in raw:
            if isinstance(alt, dict):
                out.append({k: frozenset(v or []) for k, v in alt.items() if isinstance(v, list) or v is None})
        return out

    def _effective_security(self, spec: Spec, op: dict, opl: Loc):
        if "security" in op:
            return self._alts(op["security"]), opl.child("security")
        if "security" in spec.data:
            return self._alts(spec.data["security"]), spec.root_loc.child("security")
        return None, None

    def security(self, oop, oopl, nop, nopl, ctx):
        oa, oal = self._effective_security(self.o, oop, oopl)
        na, nal = self._effective_security(self.n, nop, nopl)
        o_open = not oa or any(not alt for alt in oa)
        n_open = not na or any(not alt for alt in na)
        if o_open and not n_open:
            names = " or ".join("+".join(sorted(a)) for a in na)
            self.emit("security-added", None, oal, nal, ctx, f"Authentication is now required ({names}).")
            return
        if not o_open and n_open:
            self.emit("security-removed", None, oal, nal, ctx, "Authentication is no longer required.")
            return
        if o_open and n_open:
            return
        okeys = {frozenset(a): a for a in oa}
        nkeys = {frozenset(a): a for a in na}
        for k in okeys.keys() - nkeys.keys():
            self.emit("security-alternative-removed", None, oal, nal, ctx, f"Security alternative {'+'.join(sorted(k))} was removed.")
        for k in nkeys.keys() - okeys.keys():
            self.emit("security-alternative-added", None, oal, nal, ctx, f"Security alternative {'+'.join(sorted(k))} was added.")
        for k in okeys.keys() & nkeys.keys():
            for scheme in sorted(k):
                added = sorted(nkeys[k][scheme] - okeys[k][scheme])
                removed = sorted(okeys[k][scheme] - nkeys[k][scheme])
                if added:
                    self.emit("security-scope-added", None, oal, nal, ctx, f"Scheme '{scheme}' now also needs scopes: {', '.join(added)}.")
                if removed:
                    self.emit("security-scope-removed", None, oal, nal, ctx, f"Scheme '{scheme}' no longer needs scopes: {', '.join(removed)}.")

    # ------------------------------------------------------------ paths and operations
    def paths(self):
        op_, opl = self.o.get(self.o.data, self.o.root_loc, "paths")
        np_, npl = self.n.get(self.n.data, self.n.root_loc, "paths")
        op_, np_ = op_ if isinstance(op_, dict) else {}, np_ if isinstance(np_, dict) else {}
        oidx = {}
        for p in op_:
            oidx.setdefault(_norm_path(p), p)
        nidx = {}
        for p in np_:
            nidx.setdefault(_norm_path(p), p)
        for key in sorted(oidx.keys() - nidx.keys()):
            p = oidx[key]
            self.emit("path-removed", None, opl.child(p), None, p, f"Path {p} was removed.")
        for key in sorted(nidx.keys() - oidx.keys()):
            p = nidx[key]
            self.emit("path-added", None, None, npl.child(p), p, f"Path {p} was added.")
        for key in sorted(oidx.keys() & nidx.keys()):
            self.path_item(oidx[key], nidx[key], opl, npl, op_, np_)

    def path_item(self, opath, npath, opl, npl, op_, np_):
        oi, oil = self.o.get(op_, opl, opath)
        ni, nil = self.n.get(np_, npl, npath)
        oi, ni = _as_schema(oi), _as_schema(ni)
        for m in METHODS:
            ctx = f"{m.upper()} {npath}"
            if m in oi and m not in ni:
                self.emit("operation-removed", None, oil.child(m), None, f"{m.upper()} {opath}", f"Operation {m.upper()} {opath} was removed.")
            elif m in ni and m not in oi:
                self.emit("operation-added", None, None, nil.child(m), ctx, f"Operation {m.upper()} {npath} was added.")
            elif m in oi:
                oop, oopl = self.o.get(oi, oil, m)
                nop, nopl = self.n.get(ni, nil, m)
                self.operation(_as_schema(oop), oopl, _as_schema(nop), nopl, oi, oil, ni, nil, ctx, opath, npath)

    def operation(self, oop, oopl, nop, nopl, oi, oil, ni, nil, ctx, opath, npath):
        oid, nid = oop.get("operationId"), nop.get("operationId")
        if oid and oid != nid:
            what = f"changed from '{oid}' to '{nid}'" if nid else f"'{oid}' was removed"
            self.emit("operation-id-changed", None, oopl.child("operationId"), nopl.child("operationId") if nid else None, ctx, f"operationId {what}.")
        if nop.get("deprecated") is True and oop.get("deprecated") is not True:
            self.emit("operation-deprecated", None, oopl, nopl.child("deprecated"), ctx, "Operation is now deprecated.")
        self.parameters(oi, oil, oop, oopl, ni, nil, nop, nopl, ctx, opath, npath)
        self.request_body(oop, oopl, nop, nopl, ctx)
        self.responses(oop, oopl, nop, nopl, ctx)
        self.security(oop, oopl, nop, nopl, ctx)

    # ------------------------------------------------------------ parameters
    def _params(self, spec: Spec, item, il, op, opl, path: str) -> dict:
        """Key parameters by (in, name); path parameters by their position, so renaming {id} is not a change."""
        slots = re.findall(r"\{([^}/]*)\}", path)
        out = {}
        for container, cl in ((item, il), (op, opl)):
            plist, pl = spec.get(container, cl, "parameters")
            if not isinstance(plist, list):
                continue
            for i, raw in enumerate(plist):
                p, loc = spec.resolve(raw, pl.child(i))
                if not isinstance(p, dict):
                    continue
                where, name = p.get("in"), str(p.get("name", ""))
                if where == "header" and name.lower() in IGNORED_HEADERS:
                    continue
                if where == "path" and name in slots:
                    out[("path", f"{{{slots.index(name)}}}")] = (p, loc)
                else:
                    out[(where, name.lower() if where == "header" else name)] = (p, loc)
        return out

    @staticmethod
    def _style(p: dict) -> tuple[str, bool]:
        style = p.get("style") or ("form" if p.get("in") in ("query", "cookie") else "simple")
        explode = p.get("explode")
        return style, (style == "form") if explode is None else bool(explode)

    def _param_schema(self, spec: Spec, p, pl):
        if "schema" in p:
            return spec.get(p, pl, "schema")
        content = p.get("content")
        if isinstance(content, dict) and content:
            mt = next(iter(content))
            return spec.get(p, pl, "content", mt, "schema")
        return None, None

    def parameters(self, oi, oil, oop, oopl, ni, nil, nop, nopl, ctx, opath, npath):
        o = self._params(self.o, oi, oil, oop, oopl, opath)
        n = self._params(self.n, ni, nil, nop, nopl, npath)
        removed, added = set(o) - set(n), set(n) - set(o)

        def nm(d, k):
            return str(d[k][0].get("name", k[1]))

        for k in sorted(removed, key=str):
            twin = next((a for a in sorted(added, key=str) if a[1].lower() == k[1].lower()), None)
            if twin:
                removed.discard(k)
                added.discard(twin)
                self.emit("param-location-changed", "request", o[k][1], n[twin][1], ctx, f"Parameter '{nm(o, k)}' moved from {k[0]} to {twin[0]}.")
        for k in sorted(removed, key=str):
            self.emit("param-removed", "request", o[k][1], None, ctx, f"{k[0]} parameter '{nm(o, k)}' was removed.")
        for k in sorted(added, key=str):
            p = n[k][0]
            req = p.get("required") is True or k[0] == "path"
            rule = "param-added-required" if req else "param-added-optional"
            self.emit(rule, "request", None, n[k][1], ctx, f"{'Required' if req else 'Optional'} {k[0]} parameter '{nm(n, k)}' was added.")
        for k in sorted(set(o) & set(n), key=str):
            (po, pol), (pn, pnl) = o[k], n[k]
            ro, rn = po.get("required") is True or k[0] == "path", pn.get("required") is True or k[0] == "path"
            if rn and not ro:
                self.emit("param-became-required", "request", pol, pnl, ctx, f"{k[0]} parameter '{nm(n, k)}' is now required.")
            elif ro and not rn:
                self.emit("param-became-optional", "request", pol, pnl, ctx, f"{k[0]} parameter '{nm(n, k)}' is now optional.")
            if self._style(po) != self._style(pn):
                self.emit("param-style-changed", "request", pol, pnl, ctx,
                          f"{k[0]} parameter '{nm(n, k)}' serialization changed from {self._style(po)} to {self._style(pn)}.")
            so, sol = self._param_schema(self.o, po, pol)
            sn, snl = self._param_schema(self.n, pn, pnl)
            if so is not None or sn is not None:
                self.schema(so, sol, sn, snl, "request", ctx, f"{k[0]} parameter '{nm(n, k)}'")

    # ------------------------------------------------------------ bodies and responses
    @staticmethod
    def _media(content) -> dict[str, str]:
        return {str(k).lower(): k for k in content} if isinstance(content, dict) else {}

    def request_body(self, oop, oopl, nop, nopl, ctx):
        ob, obl = self.o.get(oop, oopl, "requestBody")
        nb, nbl = self.n.get(nop, nopl, "requestBody")
        if ob is None and nb is None:
            return
        if ob is None:
            req = isinstance(nb, dict) and nb.get("required") is True
            self.emit("request-body-added-required" if req else "request-body-added-optional", "request", None, nbl, ctx,
                      f"A {'required' if req else 'optional'} request body was added.")
            return
        if nb is None:
            self.emit("request-body-removed", "request", obl, None, ctx, "The request body was removed.")
            return
        ob, nb = _as_schema(ob), _as_schema(nb)
        if nb.get("required") is True and ob.get("required") is not True:
            self.emit("request-body-became-required", "request", obl, nbl, ctx, "The request body is now required.")
        elif ob.get("required") is True and nb.get("required") is not True:
            self.emit("request-body-became-optional", "request", obl, nbl, ctx, "The request body is now optional.")
        om, nm = self._media(ob.get("content")), self._media(nb.get("content"))
        for mt in sorted(om.keys() - nm.keys()):
            self.emit("request-media-type-removed", "request", obl.child("content", om[mt]), None, ctx, f"Request media type {mt} was removed.")
        for mt in sorted(nm.keys() - om.keys()):
            self.emit("request-media-type-added", "request", None, nbl.child("content", nm[mt]), ctx, f"Request media type {mt} was added.")
        for mt in sorted(om.keys() & nm.keys()):
            so, sol = self.o.get(ob, obl, "content", om[mt], "schema")
            sn, snl = self.n.get(nb, nbl, "content", nm[mt], "schema")
            if sol is None:
                sol = obl.child("content", om[mt])
                so = None
            if snl is None:
                snl = nbl.child("content", nm[mt])
                sn = None
            self.schema(so, sol, sn, snl, "request", ctx, f"request body [{mt}]")

    def responses(self, oop, oopl, nop, nopl, ctx):
        orr, orl = self.o.get(oop, oopl, "responses")
        nrr, nrl = self.n.get(nop, nopl, "responses")
        orr, nrr = orr if isinstance(orr, dict) else {}, nrr if isinstance(nrr, dict) else {}
        ok, nk = {str(k).upper(): k for k in orr}, {str(k).upper(): k for k in nrr}
        for code in sorted(ok.keys() - nk.keys()):
            rule = "response-success-status-removed" if code.startswith("2") else "response-error-status-removed"
            self.emit(rule, "response", orl.child(ok[code]), None, ctx, f"Response {code} was removed.")
        for code in sorted(nk.keys() - ok.keys()):
            rule = "response-success-status-added" if code.startswith("2") else "response-error-status-added"
            self.emit(rule, "response", None, nrl.child(nk[code]), ctx, f"Response {code} was added.")
        for code in sorted(ok.keys() & nk.keys()):
            a, al = self.o.get(orr, orl, ok[code])
            b, bl = self.n.get(nrr, nrl, nk[code])
            a, b = _as_schema(a), _as_schema(b)
            om, nm = self._media(a.get("content")), self._media(b.get("content"))
            for mt in sorted(om.keys() - nm.keys()):
                self.emit("response-media-type-removed", "response", al.child("content", om[mt]), None, ctx, f"Response {code} media type {mt} was removed.")
            for mt in sorted(nm.keys() - om.keys()):
                self.emit("response-media-type-added", "response", None, bl.child("content", nm[mt]), ctx, f"Response {code} media type {mt} was added.")
            for mt in sorted(om.keys() & nm.keys()):
                so, sol = self.o.get(a, al, "content", om[mt], "schema")
                sn, snl = self.n.get(b, bl, "content", nm[mt], "schema")
                sol = sol or al.child("content", om[mt])
                snl = snl or bl.child("content", nm[mt])
                self.schema(so, sol, sn, snl, "response", ctx, f"response {code} [{mt}]")
            oh, nh = a.get("headers") or {}, b.get("headers") or {}
            if isinstance(oh, dict) and isinstance(nh, dict):
                ohk, nhk = {k.lower(): k for k in oh}, {k.lower(): k for k in nh}
                for h in sorted(ohk.keys() - nhk.keys()):
                    self.emit("response-header-removed", "response", al.child("headers", ohk[h]), None, ctx, f"Response {code} header {ohk[h]} was removed.")
                for h in sorted(ohk.keys() & nhk.keys()):
                    ho, hol = self.o.get(a, al, "headers", ohk[h])
                    hn, hnl = self.n.get(b, bl, "headers", nhk[h])
                    so, sol = self.o.get(ho, hol, "schema") if isinstance(ho, dict) and "schema" in ho else (None, hol)
                    sn, snl = self.n.get(hn, hnl, "schema") if isinstance(hn, dict) and "schema" in hn else (None, hnl)
                    self.schema(so, sol, sn, snl, "response", ctx, f"response {code} header {nhk[h]}")

    # ------------------------------------------------------------ schemas
    def schema(self, o, ol, n, nl, side, ctx, where, stack=frozenset()):
        if ol is not None and o is not None:
            o, ol = self.o.resolve(o, ol)
        if nl is not None and n is not None:
            n, nl = self.n.resolve(n, nl)
        key = (ol, nl)
        if key in stack or len(stack) > MAX_DEPTH:
            return
        stack = stack | {key}
        o, n = _as_schema(o), _as_schema(n)

        def emit(rule, msg, a=ol, b=nl):
            self.emit(rule, side, a, b, ctx, f"{where}: {msg}")

        # Types
        ot, nt = _types(o), _types(n)
        rel = "same"
        if ot is not None and nt is not None:
            if "null" in ot and "null" not in nt:
                emit("nullable-removed", "null is no longer allowed.")
            elif "null" in nt and "null" not in ot:
                emit("nullable-added", "null is now allowed.")
            a, b = ot - {"null"}, nt - {"null"}
            if a != b:
                fwd, back = _covers(b, a), _covers(a, b)
                rel = "same" if fwd and back else "widened" if fwd else "narrowed" if back else "changed"
        elif ot is None and nt is not None:
            rel = "narrowed"
        elif ot is not None and nt is None:
            rel = "widened"
        if rel == "changed":
            emit("type-changed", f"type changed from {_fmt_types(ot)} to {_fmt_types(nt)}.")
            return
        if rel != "same":
            emit(f"type-{rel}", f"type {rel} from {_fmt_types(ot)} to {_fmt_types(nt)}.")

        self._enum(o, n, emit)
        self._format(o, n, emit)
        self._constraints(o, n, emit)
        if ("default" in o or "default" in n) and _canon(o.get("default")) != _canon(n.get("default")):
            emit("default-changed", f"default changed from {_canon(o.get('default'))} to {_canon(n.get('default'))}.")
        self._properties(o, ol, n, nl, side, ctx, where, stack, emit)
        self._additional(o, ol, n, nl, side, ctx, where, stack, emit)
        if "items" in o or "items" in n:
            io, iol = self.o.get(o, ol, "items") if "items" in o else (None, None)
            in_, inl = self.n.get(n, nl, "items") if "items" in n else (None, None)
            self.schema(io, iol or ol, in_, inl or nl, side, ctx, f"{where}[]", stack)
        self._composition(o, ol, n, nl, side, ctx, where, stack, emit)

    def _enum(self, o, n, emit):
        oe, ne = _enum(o), _enum(n)
        if oe is None and ne is None:
            return
        if oe is None:
            emit("enum-added", f"values are now limited to {', '.join(_canon(v) for v in ne)}.")
        elif ne is None:
            emit("enum-removed", "the enum restriction was removed.")
        else:
            oc, nc = {_canon(v) for v in oe}, {_canon(v) for v in ne}
            if nc - oc:
                emit("enum-value-added", f"enum values added: {', '.join(sorted(nc - oc))}.")
            if oc - nc:
                emit("enum-value-removed", f"enum values removed: {', '.join(sorted(oc - nc))}.")

    def _format(self, o, n, emit):
        of, nf = o.get("format"), n.get("format")
        if of == nf:
            return
        if of is None:
            emit("format-added", f"format '{nf}' was added.")
        elif nf is None:
            emit("format-removed", f"format '{of}' was removed.")
        else:
            emit("format-changed", f"format changed from '{of}' to '{nf}'.")

    def _constraints(self, o, n, emit):
        for k in UPPER:
            a, b = _num(o.get(k)), _num(n.get(k))
            if a == b:
                continue
            if a is None or (b is not None and b < a):
                emit("constraint-tightened", f"{k} {'set to ' + str(b) if a is None else f'lowered from {a} to {b}'}.")
            else:
                emit("constraint-loosened", f"{k} {'removed' if b is None else f'raised from {a} to {b}'}.")
        for k in LOWER:
            a, b = _num(o.get(k)) or Decimal(0), _num(n.get(k)) or Decimal(0)
            if a == b:
                continue
            if b > a:
                emit("constraint-tightened", f"{k} raised from {a} to {b}.")
            else:
                emit("constraint-loosened", f"{k} lowered from {a} to {b}.")
        for lower in (True, False):
            a, b = _bound(o, lower), _bound(n, lower)
            name = "minimum" if lower else "maximum"
            if a == b:
                continue
            if a is None:
                emit("constraint-tightened", f"{name} {_bound_str(b, lower)} was added.")
            elif b is None:
                emit("constraint-loosened", f"{name} {_bound_str(a, lower)} was removed.")
            elif _bound_tighter(a, b, lower):
                emit("constraint-tightened", f"{name} tightened from {_bound_str(a, lower)} to {_bound_str(b, lower)}.")
            else:
                emit("constraint-loosened", f"{name} loosened from {_bound_str(a, lower)} to {_bound_str(b, lower)}.")
        ua, ub = o.get("uniqueItems") is True, n.get("uniqueItems") is True
        if ub and not ua:
            emit("constraint-tightened", "items must now be unique.")
        elif ua and not ub:
            emit("constraint-loosened", "items no longer need to be unique.")
        pa, pb = o.get("pattern"), n.get("pattern")
        if pa != pb:
            if pa is None:
                emit("constraint-tightened", f"pattern {pb!r} was added.")
            elif pb is None:
                emit("constraint-loosened", f"pattern {pa!r} was removed.")
            else:
                emit("constraint-changed", f"pattern changed from {pa!r} to {pb!r}.")
        ma, mb = _num(o.get("multipleOf")), _num(n.get("multipleOf"))
        if ma != mb:
            if ma is None:
                emit("constraint-tightened", f"multipleOf {mb} was added.")
            elif mb is None:
                emit("constraint-loosened", f"multipleOf {ma} was removed.")
            elif mb % ma == 0:
                emit("constraint-tightened", f"multipleOf changed from {ma} to {mb}.")
            elif ma % mb == 0:
                emit("constraint-loosened", f"multipleOf changed from {ma} to {mb}.")
            else:
                emit("constraint-changed", f"multipleOf changed from {ma} to {mb}.")

    def _properties(self, o, ol, n, nl, side, ctx, where, stack, emit):
        op_ = o.get("properties") if isinstance(o.get("properties"), dict) else {}
        np_ = n.get("properties") if isinstance(n.get("properties"), dict) else {}
        oreq = {x for x in o.get("required", []) if isinstance(x, str)} if isinstance(o.get("required"), list) else set()
        nreq = {x for x in n.get("required", []) if isinstance(x, str)} if isinstance(n.get("required"), list) else set()
        skip_flag = "readOnly" if side == "request" else "writeOnly"
        for name in sorted(op_.keys() | np_.keys()):
            po, pol = self.o.get(o, ol, "properties", name) if name in op_ else (None, None)
            pn, pnl = self.n.get(n, nl, "properties", name) if name in np_ else (None, None)
            if any(isinstance(x, dict) and x.get(skip_flag) is True for x in (po, pn)):
                continue
            label = f"property '{name}'"
            if pol and not pnl:
                emit("property-removed", f"{label} was removed.", pol, nl and nl.child("properties"))
            elif pnl and not pol:
                if side == "request" and name in nreq:
                    emit("request-property-added-required", f"required {label} was added.", ol and ol.child("properties"), pnl)
                else:
                    emit("property-added", f"{label} was added.", ol and ol.child("properties"), pnl)
            else:
                if name in nreq and name not in oreq:
                    emit("required-added", f"{label} is now required.", pol, pnl)
                elif name in oreq and name not in nreq:
                    emit("required-removed", f"{label} is no longer required.", pol, pnl)
                self.schema(po, pol, pn, pnl, side, ctx, f"{where}.{name}", stack)

    def _additional(self, o, ol, n, nl, side, ctx, where, stack, emit):
        def kind(s):
            v = s.get("additionalProperties")
            if v is False:
                return "closed"
            if isinstance(v, dict) and v:
                return "schema"
            return "open"

        a, b = kind(o), kind(n)
        if a == b == "schema":
            ao, aol = self.o.get(o, ol, "additionalProperties")
            an, anl = self.n.get(n, nl, "additionalProperties")
            self.schema(ao, aol, an, anl, side, ctx, f"{where}.*", stack)
        elif (a, b) in (("open", "closed"), ("open", "schema"), ("schema", "closed")):
            emit("additional-properties-restricted", f"additionalProperties changed from {a} to {b}.")
        elif a != b:
            emit("additional-properties-allowed", f"additionalProperties changed from {a} to {b}.")

    def _composition(self, o, ol, n, nl, side, ctx, where, stack, emit):
        for kw in ("oneOf", "anyOf", "allOf"):
            a = o.get(kw) if isinstance(o.get(kw), list) else None
            b = n.get(kw) if isinstance(n.get(kw), list) else None
            if a is None and b is None:
                continue
            if (a is None) != (b is None):
                emit("composition-changed", f"{kw} was {'added' if a is None else 'removed'}.")
                continue

            def keyed(lst):
                out, plain = {}, 0
                for i, m in enumerate(lst):
                    if isinstance(m, dict) and isinstance(m.get("$ref"), str):
                        out.setdefault(("ref", m["$ref"].rsplit("/", 1)[-1]), i)
                    else:
                        out[("idx", plain)] = i
                        plain += 1
                return out

            ka, kb = keyed(a), keyed(b)
            added_rule, removed_rule = ("allof-member-added", "allof-member-removed") if kw == "allOf" else (
                "composition-variant-added", "composition-variant-removed")
            for k in sorted(ka.keys() - kb.keys()):
                emit(removed_rule, f"{kw} member {k[1] if k[0] == 'ref' else '#' + str(ka[k])} was removed.", ol.child(kw, ka[k]), nl and nl.child(kw))
            for k in sorted(kb.keys() - ka.keys()):
                emit(added_rule, f"{kw} member {k[1] if k[0] == 'ref' else '#' + str(kb[k])} was added.", ol and ol.child(kw), nl.child(kw, kb[k]))
            for k in sorted(ka.keys() & kb.keys()):
                mo, mol = self.o.get(o, ol, kw, ka[k])
                mn, mnl = self.n.get(n, nl, kw, kb[k])
                self.schema(mo, mol, mn, mnl, side, ctx, f"{where} ({kw} {k[1] if k[0] == 'ref' else '#' + str(kb[k])})", stack)


def _count_ops(spec: Spec) -> int:
    paths, pl = spec.get(spec.data, spec.root_loc, "paths")
    total = 0
    for p in paths if isinstance(paths, dict) else {}:
        item, _ = spec.get(paths, pl, p)
        total += sum(1 for m in METHODS if isinstance(item, dict) and m in item)
    return total


def _info(spec: Spec, label: str) -> SpecInfo:
    info = spec.data.get("info") if isinstance(spec.data.get("info"), dict) else {}
    return SpecInfo(label, str(info.get("title", "")), str(info.get("version", "")), spec.version, _count_ops(spec))


def diff_specs(old: Spec, new: Spec, old_label: str | None = None, new_label: str | None = None) -> DiffResult:
    findings = Differ(old, new).run()
    return DiffResult(_info(old, old_label or Path(old.main_file).name), _info(new, new_label or Path(new.main_file).name), findings)


def diff_files(old_path, new_path, root=None) -> DiffResult:
    return diff_specs(Spec(old_path, root), Spec(new_path, root), str(old_path), str(new_path))
