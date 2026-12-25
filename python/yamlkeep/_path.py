"""Paths as people write them: `spec.containers[0].image`."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from . import _values
from .errors import EditError

Path = tuple[Any, ...]

_PLAIN = re.compile(r"[^.\[\]\"']+")
_INDEX = re.compile(r"\[(-?\d+)\]")


def parse_path(text: str) -> Path:
    """Splits a path at its dots. `[0]` is an index, and quotes hold keys with special characters:
    `metadata.annotations."example.com/role"`. A lone `.` is the whole document."""
    if text in ("", "."):
        return ()
    steps: list[Any] = []
    i = 1 if text[0] == "." else 0
    need_key = True
    while i < len(text):
        c = text[i]
        if c == "[":
            m = _INDEX.match(text, i)
            if m:
                steps.append(int(m[1]))
                i = m.end()
                need_key = False
                continue
            if text[i + 1 : i + 2] not in ("'", '"'):
                raise EditError(f"in the path {text!r}: '[' needs a number or a quoted key")
            key, i = _quoted(text, i + 1)
            if text[i : i + 1] != "]":
                raise EditError(f"in the path {text!r}: ']' is missing")
            steps.append(key)
            i += 1
            need_key = False
            continue
        if c == "." and not need_key:
            i += 1
            need_key = True
            continue
        if not need_key:
            raise EditError(f"in the path {text!r}: expected '.' or '[' at character {i + 1}")
        if c in "\"'":
            key, i = _quoted(text, i)
        else:
            m = _PLAIN.match(text, i)
            if not m:
                raise EditError(f"in the path {text!r}: a key is missing at character {i + 1}")
            key, i = m[0], m.end()
        steps.append(key)
        need_key = False
    if need_key:
        raise EditError(f"the path {text!r} ends with a dot")
    return tuple(steps)


def _quoted(text: str, i: int) -> tuple[str, int]:
    quote = text[i]
    end = text.find(quote, i + 1)
    if end < 0:
        raise EditError(f"in the path {text!r}: a quote is never closed")
    return text[i + 1 : end], end + 1


def as_path(path: Any) -> Path:
    """A string is split with `parse_path`; a list or tuple is taken as it is."""
    if isinstance(path, str):
        return parse_path(path)
    if isinstance(path, Iterable) and not isinstance(path, (bytes, bytearray)):
        return tuple(path)
    return (path,)


def encode_path(path: Path) -> bytes:
    return _values.to_bytes("[" + ", ".join(_values.encode(step) for step in path) + "]")


def plain_step(step: Any) -> Any:
    """A key as the engine gives it back: an enum that is a str becomes that str."""
    if isinstance(step, str):
        return str.__str__(step)
    if isinstance(step, int) and not isinstance(step, bool):
        return int(step)
    return step


def same_step(a: Any, b: Any) -> bool:
    # In Python 1 == True == 1.0, but in YAML these are three keys.
    return type(a) is type(b) and bool(a == b)


def starts_with(path: Path, prefix: Path) -> bool:
    return len(path) >= len(prefix) and all(same_step(a, b) for a, b in zip(path, prefix))
