import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

from openapi_diff.diff import diff_files
from openapi_diff.loader import RefError, Spec, SpecError, is_within, parse_text, ref_target_path


def write(p: Path, text: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


MINI = "openapi: 3.0.3\ninfo: {title: t, version: '1'}\npaths: {}\n"


def test_yaml_and_json_parse_the_same():
    y = parse_text("openapi: 3.1.0\npaths:\n  /a:\n    get:\n      responses:\n        200: {description: ok}\n")
    j = parse_text(json.dumps({"openapi": "3.1.0", "paths": {"/a": {"get": {"responses": {"200": {"description": "ok"}}}}}}))
    assert y == j


def test_yaml_dates_and_int_keys_become_strings():
    d = parse_text("a: 2026-01-02\n404: x\n")
    assert d == {"a": "2026-01-02", "404": "x"}


def test_alias_bomb_refused():
    text = "a: &a [x, x]\nb: [" + ", ".join(["*a"] * 1500) + "]\n"
    with pytest.raises(SpecError, match="aliases"):
        parse_text(text)


@pytest.mark.parametrize("root,target,ok", [
    ("/srv/api", "/srv/api/schemas/a.yaml", True),
    ("/srv/api", "/srv/api", True),
    ("/srv/api", "/srv/api/../secret.yaml", False),
    ("/srv/api", "/srv/apiary/a.yaml", False),
    ("/srv/api", "/srv/api/x/../../api/a.yaml", True),
    ("/srv/api", "/etc/passwd", False),
])
def test_is_within_posix(root, target, ok):
    assert is_within(PurePosixPath(root), PurePosixPath(target)) is ok


@pytest.mark.parametrize("root,target,ok", [
    (r"C:\specs", r"C:\specs\schemas\a.yaml", True),
    (r"C:\specs", r"c:\SPECS\Schemas\a.yaml", True),
    (r"C:\specs", r"C:\specs\..\Windows\win.ini", False),
    (r"C:\specs", r"D:\specs\a.yaml", False),
    (r"C:\specs", r"C:\specsx\a.yaml", False),
    (r"\\host\share\specs", r"\\host\share\specs\a.yaml", True),
    (r"\\host\share\specs", r"\\other\share\specs\a.yaml", False),
])
def test_is_within_windows(root, target, ok):
    assert is_within(PureWindowsPath(root), PureWindowsPath(target)) is ok


def test_is_within_rejects_mixed_flavors():
    with pytest.raises(TypeError):
        is_within(PurePosixPath("/a"), PureWindowsPath(r"C:\a"))


@pytest.mark.parametrize("ref", [
    "https://evil.example.com/x.yaml", "http://example.test/a.yaml", "file:///etc/passwd", "//host/x.yaml",
    "/etc/passwd", "../outside.yaml", "sub/../../outside.yaml", "%2e%2e/outside.yaml",
])
def test_ref_target_refused_posix(ref):
    with pytest.raises(RefError):
        ref_target_path(PurePosixPath("/srv/api"), PurePosixPath("/srv/api"), ref)


@pytest.mark.parametrize("ref", [
    r"..\outside.yaml", r"C:\Windows\win.ini", r"C:outside.yaml", r"\\host\share\x.yaml", "https://example.com/a.yaml",
    r"sub\..\..\outside.yaml",
])
def test_ref_target_refused_windows(ref):
    with pytest.raises(RefError):
        ref_target_path(PureWindowsPath(r"C:\specs"), PureWindowsPath(r"C:\specs"), ref)


def test_ref_target_allowed_both_flavors():
    assert ref_target_path(PurePosixPath("/srv/api"), PurePosixPath("/srv/api/v1"), "../common.yaml") == PurePosixPath("/srv/api/common.yaml")
    assert ref_target_path(PureWindowsPath(r"C:\specs"), PureWindowsPath(r"C:\specs\v1"), "../common.yaml") == PureWindowsPath(r"C:\specs\common.yaml")
    assert ref_target_path(PureWindowsPath(r"C:\specs"), PureWindowsPath(r"C:\specs"), r"sub\a.yaml") == PureWindowsPath(r"C:\specs\sub\a.yaml")


def _spec_with_ref(ref):
    return ("openapi: 3.0.3\ninfo: {title: t, version: '1'}\npaths:\n  /a:\n    get:\n      responses:\n        '200':\n"
            "          description: ok\n          content:\n            application/json:\n              schema:\n"
            f"                $ref: '{ref}'\n")


def test_on_disk_relative_ref_inside_root(tmp_path):
    write(tmp_path / "schemas" / "a.yaml", "Thing: {type: object, properties: {x: {type: string}}}\n")
    write(tmp_path / "old.yaml", _spec_with_ref("schemas/a.yaml#/Thing"))
    write(tmp_path / "new.yaml", _spec_with_ref("schemas/a.yaml#/Thing"))
    assert diff_files(tmp_path / "old.yaml", tmp_path / "new.yaml").findings == []


def test_on_disk_dotdot_escape_refused(tmp_path):
    root = tmp_path / "root"
    write(tmp_path / "secret.yaml", "Thing: {type: string}\n")
    write(root / "old.yaml", _spec_with_ref("../secret.yaml#/Thing"))
    write(root / "new.yaml", MINI)
    with pytest.raises(RefError, match="outside the root"):
        diff_files(root / "old.yaml", root / "new.yaml")


def test_on_disk_nested_dotdot_escape_refused(tmp_path):
    root = tmp_path / "root"
    write(tmp_path / "secret.yaml", "Thing: {type: string}\n")
    write(root / "sub" / "hop.yaml", "Thing: {$ref: '../../secret.yaml#/Thing'}\n")
    write(root / "old.yaml", _spec_with_ref("sub/hop.yaml#/Thing"))
    write(root / "new.yaml", _spec_with_ref("sub/hop.yaml#/Thing"))
    with pytest.raises(RefError, match="outside the root"):
        diff_files(root / "old.yaml", root / "new.yaml")


def test_explicit_root_allows_sibling_folder(tmp_path):
    write(tmp_path / "shared" / "a.yaml", "Thing: {type: string}\n")
    write(tmp_path / "v1" / "old.yaml", _spec_with_ref("../shared/a.yaml#/Thing"))
    write(tmp_path / "v1" / "new.yaml", _spec_with_ref("../shared/a.yaml#/Thing"))
    assert diff_files(tmp_path / "v1" / "old.yaml", tmp_path / "v1" / "new.yaml", root=tmp_path).findings == []


def test_symlink_escape_refused(tmp_path):
    root = tmp_path / "root"
    write(tmp_path / "secret.yaml", "Thing: {type: string}\n")
    root.mkdir()
    try:
        os.symlink(tmp_path / "secret.yaml", root / "link.yaml")
    except (OSError, NotImplementedError):
        pytest.skip("cannot create symlinks here")
    write(root / "old.yaml", _spec_with_ref("link.yaml#/Thing"))
    write(root / "new.yaml", MINI)
    with pytest.raises(RefError):
        diff_files(root / "old.yaml", root / "new.yaml")


def test_http_ref_refused_on_disk(tmp_path):
    write(tmp_path / "old.yaml", _spec_with_ref("https://schemas.example.com/a.yaml#/Thing"))
    write(tmp_path / "new.yaml", MINI)
    with pytest.raises(RefError, match="not allowed"):
        diff_files(tmp_path / "old.yaml", tmp_path / "new.yaml")


def test_pure_ref_cycle_is_an_error(tmp_path):
    text = _spec_with_ref("#/components/schemas/A") + "components:\n  schemas:\n    A: {$ref: '#/components/schemas/B'}\n    B: {$ref: '#/components/schemas/A'}\n"
    write(tmp_path / "old.yaml", text)
    write(tmp_path / "new.yaml", text)
    with pytest.raises(RefError, match="circular"):
        diff_files(tmp_path / "old.yaml", tmp_path / "new.yaml")


def test_missing_pointer_is_an_error(tmp_path):
    write(tmp_path / "old.yaml", _spec_with_ref("#/components/schemas/Nope"))
    write(tmp_path / "new.yaml", MINI)
    with pytest.raises(RefError, match="does not resolve"):
        diff_files(tmp_path / "old.yaml", tmp_path / "new.yaml")


def test_swagger_2_refused(tmp_path):
    write(tmp_path / "s.yaml", "swagger: '2.0'\ninfo: {title: t, version: '1'}\npaths: {}\n")
    with pytest.raises(SpecError, match=r"Swagger 2\.0"):
        Spec(tmp_path / "s.yaml")


def test_missing_file(tmp_path):
    with pytest.raises(SpecError, match="no such file"):
        Spec(tmp_path / "nope.yaml")


def test_external_pointer_display(tmp_path):
    write(tmp_path / "schemas" / "a.yaml", "Thing: {type: object, properties: {x: {type: string}}}\n")
    write(tmp_path / "schemas" / "b.yaml", "Thing: {type: object, properties: {x: {type: integer}}}\n")
    write(tmp_path / "old.yaml", _spec_with_ref("schemas/a.yaml#/Thing"))
    write(tmp_path / "new.yaml", _spec_with_ref("schemas/b.yaml#/Thing"))
    [f] = diff_files(tmp_path / "old.yaml", tmp_path / "new.yaml").findings
    assert f.rule == "type-changed"
    assert f.old == "schemas/a.yaml#/Thing/properties/x"
    assert f.new == "schemas/b.yaml#/Thing/properties/x"
