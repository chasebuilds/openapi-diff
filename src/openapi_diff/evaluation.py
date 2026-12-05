"""Synthetic evaluation: generate fictional base specs, apply labeled mutations, score the detector.

Run: ``python -m openapi_diff.evaluation --bases 30 --seed 7 --out eval``

Caveat that the README repeats: the same author wrote the generator, the mutation labels and
the rules. The numbers measure whether the tool agrees with its own author on synthetic specs,
not how it does on real APIs. A few "hard" mutations are included on purpose: they hit known
limits (allOf refactors, discriminators, reordered inline oneOf variants) and lower the scores.
"""

from __future__ import annotations

import argparse
import copy
import json
import random
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import yaml

from .diff import diff_specs
from .loader import Spec
from .rules import RULES, Severity

NOUNS = ["widgets", "gadgets", "tickets", "sensors", "recipes", "planets", "kites", "lanterns", "parcels", "meadows", "gizmos", "orbits"]
WORDS = ["alpha", "bravo", "cedar", "delta", "ember", "fjord", "garnet", "harbor", "indigo", "juniper", "kelp", "lumen"]


# ---------------------------------------------------------------- base specs
def base_spec(rng: random.Random) -> dict:
    res = rng.choice(NOUNS)
    item = res[:-1].capitalize()
    statuses = rng.sample(WORDS, rng.randint(3, 5))
    extra = rng.sample([w for w in WORDS if w not in statuses], rng.randint(1, 3))
    props = {
        "id": {"type": "string"},
        "name": {"type": "string", "maxLength": rng.choice([40, 80, 120])},
        "status": {"type": "string", "enum": statuses},
        "count": {"type": "integer", "minimum": 0},
        "created": {"type": "string", "format": "date-time"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "owner": {"type": "object", "properties": {"handle": {"type": "string"}, "level": {"type": "integer"}}},
    }
    for w in extra:
        props[w] = {"type": rng.choice(["string", "integer", "boolean"])}
    item_schema = {"type": "object", "required": ["id", "name", "status"], "properties": props}
    input_schema = {
        "type": "object", "required": ["name"],
        "properties": {"name": {"type": "string", "maxLength": props["name"]["maxLength"]}, "status": {"type": "string", "enum": list(statuses)},
                       "note": {"type": "string"}},
    }
    events = {"oneOf": [{"$ref": "#/components/schemas/CreatedEvent"}, {"$ref": "#/components/schemas/DeletedEvent"}],
              "discriminator": {"propertyName": "kind", "mapping": {"created": "#/components/schemas/CreatedEvent", "deleted": "#/components/schemas/DeletedEvent"}}}
    one = {"content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{item}"}}}}
    return {
        "openapi": "3.0.3",
        "info": {"title": f"{res.capitalize()} Service (synthetic)", "version": "1.0.0"},
        "servers": [{"url": f"https://api.example.test/{res}"}, {"url": "https://sandbox.example.com/v1"}],
        "security": [{"apiKey": []}],
        "paths": {
            f"/{res}": {
                "get": {
                    "operationId": f"list{item}s",
                    "parameters": [
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}},
                        {"name": "status", "in": "query", "schema": {"type": "string", "enum": list(statuses)}},
                    ],
                    "responses": {"200": {"description": "ok", "content": {"application/json": {"schema": {"type": "array", "items": {"$ref": f"#/components/schemas/{item}"}}}}},
                                  "400": {"description": "bad"}},
                },
                "post": {
                    "operationId": f"create{item}",
                    "requestBody": {"required": True, "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{item}Input"}}}},
                    "responses": {"201": {"description": "created", **copy.deepcopy(one)}},
                },
            },
            f"/{res}/{{id}}": {
                "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}],
                "get": {"operationId": f"get{item}", "responses": {"200": {"description": "ok", **copy.deepcopy(one)}, "404": {"description": "missing"}}},
                "delete": {"operationId": f"delete{item}", "responses": {"204": {"description": "gone"}}},
            },
            f"/{res}/{{id}}/events": {
                "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}],
                "get": {"operationId": f"list{item}Events", "responses": {"200": {"description": "ok", "content": {"application/json": {"schema": {"type": "array", "items": events}}}}}},
            },
        },
        "components": {
            "securitySchemes": {"apiKey": {"type": "apiKey", "in": "header", "name": "X-Api-Key"}},
            "schemas": {
                item: item_schema,
                f"{item}Input": input_schema,
                "CreatedEvent": {"type": "object", "required": ["kind"], "properties": {"kind": {"type": "string"}, "at": {"type": "string", "format": "date-time"}}},
                "DeletedEvent": {"type": "object", "required": ["kind"], "properties": {"kind": {"type": "string"}, "reason": {"type": "string"}}},
            },
        },
    }


# ---------------------------------------------------------------- helpers over the base shape
def _names(s):
    paths = list(s["paths"])
    item = next(k for k in s["components"]["schemas"] if not k.endswith(("Input", "Event")))
    return paths[0], paths[1], item


def _list_op(s):
    return s["paths"][_names(s)[0]]["get"]


def _param(s, name):
    return next(p for p in _list_op(s)["parameters"] if p.get("name") == name)


def _item(s):
    return s["components"]["schemas"][_names(s)[2]]


def _input(s):
    return s["components"]["schemas"][_names(s)[2] + "Input"]


# ---------------------------------------------------------------- mutations
@dataclass
class Mutation:
    name: str
    expect: frozenset  # rule ids that must be reported
    breaking: bool  # should CI fail?
    kind: str = "labeled"  # labeled | safe | hard
    also: frozenset = frozenset()  # acceptable side findings
    fn: object = None


MUTATIONS: list[Mutation] = []


def mutation(name, expect=(), breaking=False, kind="labeled", also=()):
    def deco(fn):
        MUTATIONS.append(Mutation(name, frozenset(expect), breaking, kind, frozenset(also), fn))
        return fn
    return deco


@mutation("remove path", ["path-removed"], True)
def _m1(s, r):
    del s["paths"][_names(s)[1]]


@mutation("remove operation", ["operation-removed"], True)
def _m2(s, r):
    del s["paths"][_names(s)[1]]["delete"]


@mutation("add path", ["path-added"])
def _m3(s, r):
    s["paths"]["/health"] = {"get": {"responses": {"200": {"description": "ok"}}}}


@mutation("rename operationId", ["operation-id-changed"])
def _m4(s, r):
    _list_op(s)["operationId"] += "V2"


@mutation("add required query param", ["param-added-required"], True)
def _m5(s, r):
    _list_op(s)["parameters"].append({"name": r.choice(WORDS), "in": "query", "required": True, "schema": {"type": "string"}})


@mutation("add optional query param", ["param-added-optional"])
def _m6(s, r):
    _list_op(s)["parameters"].append({"name": r.choice(WORDS), "in": "query", "schema": {"type": "string"}})


@mutation("param becomes required", ["param-became-required"], True)
def _m7(s, r):
    _param(s, "limit")["required"] = True


@mutation("param moves query to header", ["param-location-changed"], True)
def _m8(s, r):
    _param(s, "status")["in"] = "header"


@mutation("request enum value removed", ["enum-value-removed"], True)
def _m9(s, r):
    _param(s, "status")["schema"]["enum"].pop()


@mutation("request maximum tightened", ["constraint-tightened"], True)
def _m10(s, r):
    _param(s, "limit")["schema"]["maximum"] = r.choice([25, 50])


@mutation("request maximum loosened", ["constraint-loosened"])
def _m11(s, r):
    _param(s, "limit")["schema"]["maximum"] = 500


@mutation("required request property added", ["request-property-added-required"], True)
def _m12(s, r):
    _input(s)["properties"]["region"] = {"type": "string"}
    _input(s)["required"].append("region")


@mutation("optional request property added", ["property-added"])
def _m13(s, r):
    _input(s)["properties"]["region"] = {"type": "string"}


@mutation("request media type swapped", ["request-media-type-removed"], True, also=["request-media-type-added"])
def _m14(s, r):
    rb = s["paths"][_names(s)[0]]["post"]["requestBody"]
    rb["content"]["application/x-www-form-urlencoded"] = rb["content"].pop("application/json")


@mutation("request body becomes optional", ["request-body-became-optional"])
def _m15(s, r):
    s["paths"][_names(s)[0]]["post"]["requestBody"]["required"] = False


@mutation("response property removed", ["property-removed"], True)
def _m16(s, r):
    del _item(s)["properties"][r.choice(["count", "tags", "owner", "created"])]


@mutation("response enum value added", ["enum-value-added"], False)
def _m17(s, r):
    _item(s)["properties"]["status"]["enum"].append("zulu")


@mutation("response type changed", ["type-changed"], True)
def _m18(s, r):
    _item(s)["properties"]["count"]["type"] = "string"
    del _item(s)["properties"]["count"]["minimum"]


@mutation("response integer widened to number", ["type-widened"], True)
def _m19(s, r):
    _item(s)["properties"]["count"]["type"] = "number"


@mutation("response nullable added", ["nullable-added"], True)
def _m20(s, r):
    _item(s)["properties"]["name"]["nullable"] = True


@mutation("response required removed", ["required-removed"], True)
def _m21(s, r):
    _item(s)["required"].remove("status")


@mutation("success status code changed", ["response-success-status-removed"], True, also=["response-success-status-added"])
def _m22(s, r):
    resp = _list_op(s)["responses"]
    resp["206"] = resp.pop("200")


@mutation("error status added", ["response-error-status-added"])
def _m23(s, r):
    _list_op(s)["responses"]["429"] = {"description": "slow down"}


@mutation("response media type removed", ["response-media-type-removed"], True, also=["response-media-type-added"])
def _m24(s, r):
    c = _list_op(s)["responses"]["200"]["content"]
    c["application/x-ndjson"] = c.pop("application/json")


@mutation("security alternative replaced", ["security-alternative-removed"], True,
          also=["security-alternative-added", "security-scheme-added"])
def _m25(s, r):
    s["components"]["securitySchemes"]["bearer"] = {"type": "http", "scheme": "bearer"}
    s["security"] = [{"bearer": []}]


@mutation("security alternative added", ["security-alternative-added"], also=["security-scheme-added"])
def _m26(s, r):
    s["components"]["securitySchemes"]["bearer"] = {"type": "http", "scheme": "bearer"}
    s["security"].append({"bearer": []})


@mutation("api key header renamed", ["security-scheme-changed"], True)
def _m27(s, r):
    s["components"]["securitySchemes"]["apiKey"]["name"] = "X-Key"


@mutation("server removed", ["server-removed"])
def _m28(s, r):
    s["servers"].pop()


@mutation("request additionalProperties closed", ["additional-properties-restricted"], True)
def _m29(s, r):
    _input(s)["additionalProperties"] = False


@mutation("response oneOf variant added", ["composition-variant-added"], also=["property-added"])
def _m30(s, r):
    s["components"]["schemas"]["MovedEvent"] = {"type": "object", "properties": {"kind": {"type": "string"}}}
    path = _names(s)[0] + "/{id}/events"
    s["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["items"]["oneOf"].append(
        {"$ref": "#/components/schemas/MovedEvent"})


@mutation("request pattern added", ["constraint-tightened"], True)
def _m31(s, r):
    _input(s)["properties"]["name"]["pattern"] = "^[a-z]+$"


@mutation("response format changed", ["format-changed"], True)
def _m32(s, r):
    _item(s)["properties"]["created"]["format"] = "date"


@mutation("request default changed", ["default-changed"])
def _m33(s, r):
    _param(s, "limit")["schema"]["default"] = 50


@mutation("authentication made optional", ["security-removed"])
def _m34(s, r):
    s["security"].append({})


@mutation("request property removed", ["property-removed"])
def _m35(s, r):
    del _input(s)["properties"]["note"]


# Safe refactors: no finding is expected at all.
@mutation("reorder paths and keys", kind="safe")
def _s1(s, r):
    s["paths"] = dict(reversed(list(s["paths"].items())))
    for item in s["components"]["schemas"].values():
        if "properties" in item:
            keys = list(item["properties"])
            r.shuffle(keys)
            item["properties"] = {k: item["properties"][k] for k in keys}


@mutation("add descriptions and examples", kind="safe")
def _s2(s, r):
    for p in _list_op(s)["parameters"]:
        p["description"] = "Documented later."
    _item(s)["properties"]["name"]["example"] = "kelp"
    _list_op(s)["summary"] = "List them"


@mutation("inline a $ref", kind="safe")
def _s3(s, r):
    resp = s["paths"][_names(s)[1]]["get"]["responses"]["200"]["content"]["application/json"]
    resp["schema"] = copy.deepcopy(_item(s))


@mutation("extract inline schema to component", kind="safe")
def _s4(s, r):
    op = _list_op(s)
    s["components"]["schemas"]["Page"] = op["responses"]["200"]["content"]["application/json"]["schema"]
    op["responses"]["200"]["content"]["application/json"]["schema"] = {"$ref": "#/components/schemas/Page"}


@mutation("rename path parameter", kind="safe")
def _s5(s, r):
    old = _names(s)[1]
    new = old.replace("{id}", "{itemId}")
    item = s["paths"].pop(old)
    item["parameters"][0]["name"] = "itemId"
    s["paths"][new] = item


@mutation("migrate 3.0 to 3.1 with equivalent schemas", kind="safe")
def _s6(s, r):
    # SAFE_PAIRS gives the old side 3.0 forms (nullable, boolean exclusiveMinimum) and this side the 3.1 forms.
    s["openapi"] = "3.1.0"


@mutation("header name case changed", kind="safe")
def _s7(s, r):
    _list_op(s)["parameters"].append({"name": "X-Trace", "in": "header", "schema": {"type": "string"}})


@mutation("schema moved to an external file", kind="safe")
def _s8(s, r):
    s["x-external"] = True  # handled in run_case: Item moves to schemas/common.yaml


# Hard cases: known limits. The label is the truth; the tool is expected to get some wrong.
@mutation("allOf refactor with the same fields", kind="hard")
def _h1(s, r):
    item = _item(s)
    base = {"type": "object", "required": ["id"], "properties": {"id": item["properties"].pop("id")}}
    s["components"]["schemas"]["Base"] = base
    item["required"].remove("id")
    s["components"]["schemas"][_names(s)[2]] = {"allOf": [{"$ref": "#/components/schemas/Base"}, item]}


@mutation("discriminator mapping changed", ["discriminator-changed"], True, kind="hard")
def _h2(s, r):
    path = _names(s)[0] + "/{id}/events"
    disc = s["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["items"]["discriminator"]
    disc["mapping"] = {"made": disc["mapping"]["created"], "deleted": disc["mapping"]["deleted"]}


@mutation("inline oneOf variants reordered", kind="hard")
def _h3(s, r):
    path = _names(s)[0] + "/{id}/events"
    items = s["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]["items"]
    comps = s["components"]["schemas"]
    items["oneOf"] = [copy.deepcopy(comps["DeletedEvent"]), copy.deepcopy(comps["CreatedEvent"])]
    items.pop("discriminator")


@mutation("3.1 $ref sibling tightens maxLength", ["constraint-tightened"], True, kind="hard")
def _h4(s, r):
    # In 3.1, keywords next to $ref apply too. The tool follows the $ref and ignores siblings, so it misses this.
    s["openapi"] = "3.1.0"
    name = _input(s)["properties"]["name"]
    s["components"]["schemas"]["Name"] = dict(name)
    _input(s)["properties"]["name"] = {"$ref": "#/components/schemas/Name", "maxLength": 5}


SAFE_PAIRS = {
    # For the 3.0 -> 3.1 migration, the base side gets 3.0 forms and the mutant the 3.1 equivalents.
    "migrate 3.0 to 3.1 with equivalent schemas": (
        lambda s: _item(s)["properties"].update(score={"type": "number", "nullable": True, "minimum": 0, "exclusiveMinimum": True}),
        lambda s: _item(s)["properties"].update(score={"type": ["number", "null"], "exclusiveMinimum": 0}),
    ),
    "header name case changed": (
        lambda s: _list_op(s)["parameters"].append({"name": "x-trace", "in": "header", "schema": {"type": "string"}}),
        None,
    ),
}


# ---------------------------------------------------------------- running
@dataclass
class CaseResult:
    mutation: str
    kind: str
    expect: frozenset
    got: frozenset
    tp: frozenset
    fn: frozenset
    fp: frozenset
    expected_breaking: bool
    flagged_breaking: bool


def run_case(base: dict, m: Mutation, rng: random.Random, workdir: Path) -> CaseResult:
    old = copy.deepcopy(base)
    new = copy.deepcopy(base)
    pre_old, pre_new = SAFE_PAIRS.get(m.name, (None, None))
    if pre_old:
        pre_old(old)
    m.fn(new, rng)
    if pre_new:
        pre_new(new)
    if new.pop("x-external", False):
        item = _names(new)[2]
        schema = new["components"]["schemas"][item]
        (workdir / "schemas").mkdir(exist_ok=True)
        (workdir / "schemas" / "common.yaml").write_text(yaml.safe_dump({item: schema}, sort_keys=False), encoding="utf-8")
        new["components"]["schemas"][item] = {"$ref": f"schemas/common.yaml#/{item}"}
    o = Spec(workdir / "old.yaml", data=old)
    n = Spec(workdir / "new.yaml", data=new)
    findings = diff_specs(o, n).findings
    got = frozenset(f.rule for f in findings)
    tp = got & m.expect
    fn = m.expect - got
    fp = got - m.expect - m.also
    flagged = any(f.severity == Severity.BREAKING for f in findings)
    return CaseResult(m.name, m.kind, m.expect, got, tp, fn, fp, m.breaking, flagged)


def _cat(rule: str) -> str:
    return RULES[rule].category if rule in RULES else "not-modeled"


def evaluate(bases: int = 30, seed: int = 7) -> dict:
    rng = random.Random(seed)
    results: list[CaseResult] = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for _ in range(bases):
            base = base_spec(rng)
            for m in MUTATIONS:
                results.append(run_case(base, m, random.Random(rng.random()), work))
    per = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    for c in results:
        for r in c.tp:
            per[_cat(r)]["tp"] += 1
        for r in c.fn:
            per[_cat(r)]["fn"] += 1
        for r in c.fp:
            per[_cat(r)]["fp"] += 1
    classes = {}
    for cat, v in sorted(per.items()):
        p = v["tp"] / (v["tp"] + v["fp"]) if v["tp"] + v["fp"] else None
        rc = v["tp"] / (v["tp"] + v["fn"]) if v["tp"] + v["fn"] else None
        classes[cat] = {**v, "precision": p, "recall": rc}
    tp = sum(1 for c in results if c.expected_breaking and c.flagged_breaking)
    fp = sum(1 for c in results if not c.expected_breaking and c.flagged_breaking)
    fn = sum(1 for c in results if c.expected_breaking and not c.flagged_breaking)
    tn = sum(1 for c in results if not c.expected_breaking and not c.flagged_breaking)
    by_mut = defaultdict(lambda: {"cases": 0, "exact": 0, "kind": ""})
    for c in results:
        b = by_mut[c.mutation]
        b["cases"] += 1
        b["kind"] = c.kind
        b["exact"] += int(not c.fn and not c.fp)
    return {
        "seed": seed, "bases": bases, "mutations": len(MUTATIONS), "cases": len(results),
        "rule_classes": classes,
        "ci_gate": {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
                    "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None},
        "by_mutation": dict(by_mut),
    }


def _pct(x) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


def to_markdown(rep: dict) -> str:
    out = [f"Seed {rep['seed']}, {rep['bases']} synthetic base specs x {rep['mutations']} mutations = {rep['cases']} cases.", "",
           "| Rule class | TP | FP | FN | Precision | Recall |", "|---|---:|---:|---:|---:|---:|"]
    for cat, v in rep["rule_classes"].items():
        out.append(f"| {cat} | {v['tp']} | {v['fp']} | {v['fn']} | {_pct(v['precision'])} | {_pct(v['recall'])} |")
    g = rep["ci_gate"]
    out += ["", "| CI gate (fail on breaking) | TP | FP | FN | TN | Precision | Recall |", "|---|---:|---:|---:|---:|---:|---:|",
            f"| all cases | {g['tp']} | {g['fp']} | {g['fn']} | {g['tn']} | {_pct(g['precision'])} | {_pct(g['recall'])} |", "",
            "| Mutation | Kind | Cases | Exact match |", "|---|---|---:|---:|"]
    for name, v in rep["by_mutation"].items():
        out.append(f"| {name} | {v['kind']} | {v['cases']} | {v['exact']} |")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m openapi_diff.evaluation")
    ap.add_argument("--bases", type=int, default=30)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", help="folder for results.json and results.md")
    a = ap.parse_args(argv)
    rep = evaluate(a.bases, a.seed)
    md = to_markdown(rep)
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "results.json").write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
        (out / "results.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
