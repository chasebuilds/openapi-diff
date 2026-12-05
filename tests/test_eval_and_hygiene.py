from pathlib import Path

from openapi_diff.evaluation import MUTATIONS, evaluate

ROOT = Path(__file__).resolve().parent.parent
TEXT = {".py", ".md", ".toml", ".yaml", ".yml", ".json", ".txt", ".html", ".cfg", ".ini"}


def test_eval_small_run_is_consistent():
    rep = evaluate(bases=2, seed=1)
    assert rep["cases"] == 2 * len(MUTATIONS)
    for name, v in rep["by_mutation"].items():
        if v["kind"] in ("labeled", "safe"):
            assert v["exact"] == v["cases"], name
    assert rep["ci_gate"]["recall"] < 1.0  # the hard cases exist to keep this honest


def test_no_em_dash_anywhere():
    bad = []
    for p in ROOT.rglob("*"):
        skip = not p.is_file() or p.suffix not in TEXT or any(part in {".git", ".venv", "venv"} for part in p.parts)
        if not skip and chr(0x2014) in p.read_text(encoding="utf-8", errors="ignore"):
            bad.append(str(p.relative_to(ROOT)))
    assert bad == []


def test_examples_use_reserved_domains_only():
    import re
    for p in (ROOT / "examples").rglob("*.yaml"):
        for host in re.findall(r"https?://([^/\s'\"]+)", p.read_text(encoding="utf-8")):
            assert host.endswith(("example.com", "example.test")), (p, host)
