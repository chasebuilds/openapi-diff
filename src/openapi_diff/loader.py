"""Load OpenAPI 3.0/3.1 documents from JSON or YAML and resolve local $refs.

Refs are resolved lazily, on access, so recursive schemas never need to be inlined.
Allowed refs:
  * ``#/components/...`` (any JSON pointer into the same file)
  * relative file refs such as ``schemas/pet.yaml#/Pet``, resolved against the
    referencing file's folder, only when the target stays inside the root folder.
Refused: http(s) and any other URL scheme, absolute paths, and anything that leaves
the root (``../`` escapes or a symlink pointing outside).
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePath, PureWindowsPath
from urllib.parse import unquote

import yaml

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_ALIASES = 1000
MAX_REF_CHAIN = 64
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]+:")


class SpecError(Exception):
    """The input cannot be used: unreadable, not OpenAPI 3.x, or a bad $ref."""


class RefError(SpecError):
    pass


# ---------------------------------------------------------------- path containment

def normalize(path: PurePath) -> PurePath | None:
    """Collapse ``.`` and ``..`` lexically. Returns None when ``..`` climbs above the anchor."""
    parts: list[str] = []
    body = path.parts[1:] if path.anchor else path.parts
    for part in body:
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(part)
    return type(path)(path.anchor, *parts)


def is_within(root: PurePath, target: PurePath) -> bool:
    """True when ``target`` is ``root`` or below it. Lexical; works on either path flavor.

    Windows paths compare case-insensitively and must share the drive or UNC share.
    """
    if type(root) is not type(target):
        raise TypeError("root and target must be the same path flavor")
    if not root.is_absolute() or not target.is_absolute():
        return False
    nroot, ntarget = normalize(root), normalize(target)
    if nroot is None or ntarget is None:
        return False
    fold = (lambda s: s.casefold()) if isinstance(root, PureWindowsPath) else (lambda s: s)
    rparts = [fold(p) for p in nroot.parts]
    tparts = [fold(p) for p in ntarget.parts]
    return tparts[: len(rparts)] == rparts


def ref_target_path(root: PurePath, referrer_dir: PurePath, file_part: str) -> PurePath:
    """Join a ref's file part onto the referring folder and check containment.

    Works on pure paths so the same rules can be tested for Windows and POSIX.
    """
    if "\x00" in file_part:
        raise RefError("ref contains a NUL byte")
    if _SCHEME.match(file_part) or file_part.startswith(("//", "\\\\")):
        raise RefError(f"remote or URL refs are not allowed: {file_part!r}")
    rel = type(root)(unquote(file_part))
    if rel.is_absolute() or rel.anchor:
        raise RefError(f"absolute ref paths are not allowed: {file_part!r}")
    target = normalize(referrer_dir / rel)
    if target is None or not is_within(root, target):
        raise RefError(f"ref {file_part!r} points outside the root folder {str(root)!r}")
    return target


# ---------------------------------------------------------------- parsing

class _Loader(yaml.SafeLoader):
    """SafeLoader that caps alias use, so a billion-laughs file cannot explode traversal."""

    def __init__(self, stream):
        super().__init__(stream)
        self._aliases = 0

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            self._aliases += 1
            if self._aliases > MAX_ALIASES:
                raise SpecError(f"more than {MAX_ALIASES} YAML aliases")
        return super().compose_node(parent, index)


def _clean(value):
    """YAML 1.1 turns ``200:`` into an int key and ``2024-01-01`` into a date. Undo both."""
    if isinstance(value, dict):
        return {str(k).lower() if isinstance(k, bool) else str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, (_dt.date, _dt.datetime)):
        return value.isoformat()
    return value


def parse_text(text: str, name: str = "<string>"):
    stripped = text.lstrip("﻿ \t\r\n")
    try:
        if stripped.startswith(("{", "[")):
            return _clean(json.loads(stripped))
        return _clean(yaml.load(text, Loader=_Loader))
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise SpecError(f"{name}: cannot parse: {exc}") from exc


def read_file(path: Path):
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise SpecError(f"{path}: {exc.strerror or exc}") from exc
    if size > MAX_FILE_BYTES:
        raise SpecError(f"{path}: larger than {MAX_FILE_BYTES} bytes")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise SpecError(f"{path}: cannot read: {exc}") from exc
    return parse_text(text, str(path))


# ---------------------------------------------------------------- pointers

def escape(token) -> str:
    return str(token).replace("~", "~0").replace("/", "~1")


def unescape(token: str) -> str:
    return token.replace("~1", "/").replace("~0", "~")


def walk_pointer(doc, pointer: str, where: str):
    if pointer == "":
        return doc
    if not pointer.startswith("/"):
        raise RefError(f"{where}: JSON pointer must start with '/': {pointer!r}")
    node = doc
    for raw in pointer[1:].split("/"):
        token = unescape(unquote(raw))
        if isinstance(node, dict) and token in node:
            node = node[token]
        elif isinstance(node, list) and token.isdigit() and int(token) < len(node):
            node = node[int(token)]
        else:
            raise RefError(f"{where}: pointer {pointer!r} does not resolve")
    return node


@dataclass(frozen=True)
class Loc:
    """Where a node lives: a file (absolute, as a string) and a JSON pointer in it."""

    file: str
    pointer: str = ""

    def child(self, *keys) -> Loc:
        return Loc(self.file, self.pointer + "".join("/" + escape(k) for k in keys))


class Spec:
    def __init__(self, path: str | Path, root: str | Path | None = None, data: dict | None = None):
        """Load ``path``. Pass ``data`` to use an in-memory document as if it lived at ``path``."""
        p = Path(path)
        if data is None and not p.is_file():
            raise SpecError(f"{path}: no such file")
        self.main_file = p.resolve()
        self.root = Path(root).resolve() if root else self.main_file.parent
        if not is_within(self.root, self.main_file):
            raise SpecError(f"{path}: spec file is outside the root folder {self.root}")
        self._docs: dict[str, object] = {}
        if data is not None:
            self._docs[str(self.main_file)] = _clean(data)
        self.data = self._doc(str(self.main_file))
        if not isinstance(self.data, dict):
            raise SpecError(f"{path}: top level must be a mapping")
        version = str(self.data.get("openapi", ""))
        if not re.match(r"^3\.[01](\.\d+)?$", version):
            hint = " (Swagger 2.0 is not supported)" if "swagger" in self.data else ""
            raise SpecError(f"{path}: expected openapi 3.0.x or 3.1.x, got {version or 'nothing'!r}{hint}")
        self.version = version
        self.is_31 = version.startswith("3.1")
        self.check_refs()

    def check_refs(self) -> None:
        """Resolve every $ref once, up front, so a bad ref fails the run even where nothing changed."""
        todo, done = [str(self.main_file)], set()
        while todo:
            file = todo.pop()
            if file in done:
                continue
            done.add(file)
            stack = [(self._doc(file), Loc(file, ""))]
            while stack:
                node, loc = stack.pop()
                if isinstance(node, dict):
                    if "$ref" in node:
                        _, target = self.resolve(node, loc)
                        if target.file not in done:
                            todo.append(target.file)
                    stack.extend((v, loc.child(k)) for k, v in node.items() if k != "$ref")
                elif isinstance(node, list):
                    stack.extend((v, loc.child(i)) for i, v in enumerate(node))

    @property
    def root_loc(self) -> Loc:
        return Loc(str(self.main_file), "")

    def _doc(self, file: str):
        if file not in self._docs:
            fp = Path(file)
            resolved = fp.resolve()
            if not is_within(self.root, resolved):
                raise RefError(f"{file}: resolves outside the root folder (symlink?)")
            self._docs[file] = read_file(resolved)
        return self._docs[file]

    def display(self, loc: Loc | None) -> str | None:
        """Pointer as shown to users: bare for the main file, ``rel/file.yaml#/ptr`` otherwise."""
        if loc is None:
            return None
        pointer = loc.pointer or "/"
        if loc.file == str(self.main_file):
            return pointer
        try:
            rel = Path(loc.file).relative_to(self.main_file.parent).as_posix()
        except ValueError:
            rel = Path(loc.file).relative_to(self.root).as_posix()
        return f"{rel}#{pointer}"

    def rel_file(self, loc: Loc) -> str:
        return Path(loc.file).relative_to(self.root).as_posix()

    def _follow(self, ref: str, loc: Loc) -> tuple[object, Loc]:
        if not isinstance(ref, str):
            raise RefError(f"{self.display(loc)}: $ref must be a string")
        file_part, _, fragment = ref.partition("#")
        if file_part:
            referrer_dir = Path(loc.file).parent
            target = ref_target_path(PurePath(self.root), PurePath(referrer_dir), file_part)
            file = str(Path(target))
        else:
            file = loc.file
        pointer = unquote(fragment)
        node = walk_pointer(self._doc(file), pointer, f"{self.display(loc)} ($ref {ref!r})")
        return node, Loc(file, pointer)

    def resolve(self, node, loc: Loc) -> tuple[object, Loc]:
        """Follow a chain of $refs. Raises RefError on a pure cycle (A -> B -> A)."""
        seen = set()
        while isinstance(node, dict) and "$ref" in node:
            if loc in seen or len(seen) > MAX_REF_CHAIN:
                raise RefError(f"{self.display(loc)}: circular $ref chain")
            seen.add(loc)
            node, loc = self._follow(node["$ref"], loc)
        return node, loc

    def get(self, node, loc: Loc, *keys) -> tuple[object, Loc]:
        """Descend through keys, resolving refs at every step. Missing keys give (None, None)."""
        node, loc = self.resolve(node, loc)
        for key in keys:
            if (isinstance(node, dict) and key in node) or (isinstance(node, list) and isinstance(key, int) and key < len(node)):
                node, loc = self.resolve(node[key], loc.child(key))
            else:
                return None, None
        return node, loc
