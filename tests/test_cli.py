import datetime as dt
import json
import re
from pathlib import Path

import pytest

from openapi_diff.cli import main
from openapi_diff.diff import diff_files
from openapi_diff.ignore import IgnoreFileError, apply_waivers, load_waivers
from openapi_diff.rules import RULES

EX = Path(__file__).resolve().parent.parent / "examples"
OLD, NEW, IGN = str(EX / "old.yaml"), str(EX / "new.yaml"), str(EX / "openapi-diff-ignore.toml")


def test_example_exit_codes(capsys):
    assert main([OLD, NEW]) == 1
    assert main([OLD, OLD]) == 0
    assert main([OLD, NEW, "--fail-on", "never"]) == 0
    out = capsys.readouterr().out
    assert "breaking" in out


def test_fail_on_threshold(tmp_path):
    a = tmp_path / "a.yaml"
    b = tmp_path / "b.yaml"
    a.write_text("openapi: 3.0.3\ninfo: {title: t, version: '1'}\npaths: {}\n", encoding="utf-8")
    b.write_text("openapi: 3.0.3\ninfo: {title: t, version: '1'}\npaths:\n  /n: {get: {responses: {}}}\n", encoding="utf-8")
    assert main([str(a), str(b), "-o", str(tmp_path / "r.txt")]) == 0
    assert main([str(a), str(b), "--fail-on", "potentially-breaking", "-o", str(tmp_path / "r.txt")]) == 0
    assert main([str(a), str(b), "--fail-on", "non-breaking", "-o", str(tmp_path / "r.txt")]) == 1


def test_usage_errors_exit_2(tmp_path, capsys):
    assert main([OLD, str(tmp_path / "missing.yaml")]) == 2
    bad = tmp_path / "bad.yaml"
    bad.write_text("openapi: [unclosed\n", encoding="utf-8")
    assert main([OLD, str(bad)]) == 2
    with pytest.raises(SystemExit) as e:
        main([OLD])
    assert e.value.code == 2
    with pytest.raises(SystemExit) as e:
        main([OLD, NEW, "--format", "pdf"])
    assert e.value.code == 2
    assert "error" in capsys.readouterr().err


def test_ref_escape_is_usage_error(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "s.yaml").write_text("T: {type: string}\n", encoding="utf-8")
    spec = "openapi: 3.0.3\ninfo: {title: t, version: '1'}\npaths: {}\ncomponents: {schemas: {X: {$ref: '../s.yaml#/T'}}}\n"
    (root / "a.yaml").write_text(spec, encoding="utf-8")
    assert main([str(root / "a.yaml"), str(root / "a.yaml")]) == 2


def test_json_output(tmp_path):
    out = tmp_path / "r.json"
    assert main([OLD, NEW, "-f", "json", "-o", str(out)]) == 1
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["summary"]["breaking"] > 0
    f = doc["findings"][0]
    assert {"id", "severity", "side", "context", "message", "old", "new", "fingerprint"} <= set(f)
    assert f["id"] in RULES


def test_sarif_output(tmp_path):
    out = tmp_path / "r.sarif"
    main([OLD, NEW, "-f", "sarif", "-o", str(out), "--ignore", IGN])
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["version"] == "2.1.0"
    run = doc["runs"][0]
    ids = [r["id"] for r in run["tool"]["driver"]["rules"]]
    assert ids == list(RULES)
    for res in run["results"]:
        assert run["tool"]["driver"]["rules"][res["ruleIndex"]]["id"] == res["ruleId"]
        assert res["level"] in {"error", "warning", "note"}
        loc = res["locations"][0]["physicalLocation"]
        assert loc["region"]["startLine"] >= 1
        assert not re.match(r"^[A-Za-z]:", loc["artifactLocation"]["uri"])
    assert any("suppressions" in r for r in run["results"])


def test_sarif_line_numbers_point_at_the_change(tmp_path):
    out = tmp_path / "r.sarif"
    main([OLD, NEW, "-f", "sarif", "-o", str(out)])
    doc = json.loads(out.read_text(encoding="utf-8"))
    lines = (EX / "new.yaml").read_text(encoding="utf-8").splitlines()
    hit = next(r for r in doc["runs"][0]["results"] if r["ruleId"] == "request-property-added-required" and "language" in r["message"]["text"])
    line = hit["locations"][0]["physicalLocation"]["region"]["startLine"]
    assert lines[line - 1].strip() == "language:"


def test_markdown_and_text(tmp_path):
    md = tmp_path / "c.md"
    main([OLD, NEW, "-f", "markdown", "-o", str(md), "--ignore", IGN])
    text = md.read_text(encoding="utf-8")
    assert text.startswith("# API changelog")
    assert "## Breaking" in text and "## Waived" in text


def test_rules_subcommand(capsys):
    assert main(["rules"]) == 0
    out = capsys.readouterr().out
    for rid in RULES:
        assert rid in out
    assert main(["rules", "-f", "json"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == len(RULES)
    assert main(["rules", "-f", "markdown"]) == 0
    assert "| `path-removed` |" in capsys.readouterr().out


def test_html_report_is_self_contained(tmp_path):
    out = tmp_path / "r.html"
    main([OLD, NEW, "--html", str(out), "-o", str(tmp_path / "r.txt")])
    page = out.read_text(encoding="utf-8")
    assert page.startswith("<!doctype html>")
    assert "<link" not in page
    assert not re.search(r"""(src|href)\s*=\s*["']?https?:""", page)
    assert "url(http" not in page and "@import" not in page
    assert "backdrop-filter" in page and 'data-theme="dark"' in page and "prefers-color-scheme: dark" in page
    assert chr(0x2014) not in page


def test_html_escapes_script_breakout(tmp_path):
    a = tmp_path / "a.yaml"
    b = tmp_path / "b.yaml"
    a.write_text("openapi: 3.0.3\ninfo: {title: t, version: '1'}\npaths: {}\n", encoding="utf-8")
    b.write_text("openapi: 3.0.3\ninfo: {title: '</script><script>alert(1)</script>', version: '1'}\npaths:\n  '/x</script>': {get: {responses: {}}}\n", encoding="utf-8")
    out = tmp_path / "r.html"
    main([str(a), str(b), "-f", "html", "-o", str(out)])
    page = out.read_text(encoding="utf-8")
    assert "</script><script>alert(1)" not in page


# ---------------------------------------------------------------- waivers
def test_waivers_apply_and_do_not_fail_ci(tmp_path):
    ign = tmp_path / "w.toml"
    ign.write_text('[[waive]]\nrule = "*"\nreason = "big bang release"\nexpires = 2999-01-01\n', encoding="utf-8")
    assert main([OLD, NEW, "--ignore", str(ign), "-o", str(tmp_path / "r.txt")]) == 0


def test_expired_waiver_does_not_apply():
    r = diff_files(OLD, NEW)
    warnings = apply_waivers(r.findings, load_waivers(IGN), today=dt.date(2028, 1, 1))
    assert not any(f.waived for f in r.findings)
    assert any("expired" in w for w in warnings)


def test_waiver_matching_by_context_and_pointer():
    r = diff_files(OLD, NEW)
    apply_waivers(r.findings, load_waivers(IGN), today=dt.date(2026, 12, 1))
    waived = [f for f in r.findings if f.waived]
    assert waived and all(f.rule == "property-removed" and "isbn10" in f.old for f in waived)
    assert all(f.context.startswith("GET /books") for f in waived)
    assert any(f.rule == "property-removed" and not f.waived for f in r.findings)  # POST /books is not covered


@pytest.mark.parametrize("body,msg", [
    ('[[waive]]\nrule = "path-removed"\nexpires = 2027-01-01\n', "reason"),
    ('[[waive]]\nrule = "path-removed"\nreason = "x"\n', "expires"),
    ('[[waive]]\nrule = "no-such-rule"\nreason = "x"\nexpires = 2027-01-01\n', "unknown rule"),
    ('[[waive]]\nrule = "path-removed"\nreason = "x"\nexpires = 2027-01-01\ntypo = 1\n', "unknown keys"),
    ("not toml = = =\n", "invalid TOML"),
])
def test_bad_waiver_files(tmp_path, body, msg):
    p = tmp_path / "w.toml"
    p.write_text(body, encoding="utf-8")
    with pytest.raises(IgnoreFileError, match=msg):
        load_waivers(p)
    assert main([OLD, NEW, "--ignore", str(p)]) == 2
