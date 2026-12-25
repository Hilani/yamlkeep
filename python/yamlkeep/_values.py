"""Python values to the engine and back."""

from __future__ import annotations

import datetime
import json
import operator
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from . import errors

_ODD = re.compile("[\x7f-\x84\x86-\x9f\ufffe\uffff]")
_MAX_DEPTH = 200


def encode(value: Any, depth: int = 0, *, special: Callable[[Any], str | None] = lambda _: None) -> str:
    """Writes a value as flow YAML that keeps every type apart, such as `{"a": 1, 80: null}`.

    `special` writes values that this file does not know, or gives None."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    written = None if type(value) is str else special(value)
    if written is not None:
        return written
    if isinstance(value, str):
        text = json.dumps(str.__str__(value), ensure_ascii=False)
        return _ODD.sub(lambda m: f"\\u{ord(m[0]):04x}", text)
    if isinstance(value, int):
        return _int(value)
    if isinstance(value, float):
        return _float(value)
    if depth > _MAX_DEPTH:
        raise ValueError("the value is nested too deeply, or contains itself")
    if isinstance(value, Mapping):
        # Loops, because generators would take twice the stack for deeply nested values.
        out = []
        for k, v in value.items():
            out.append(f"{encode(k, depth + 1, special=special)}: {encode(v, depth + 1, special=special)}")
        return "{" + ", ".join(out) + "}"
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray, memoryview)):
        out = []
        for v in value:
            out.append(encode(v, depth + 1, special=special))
        return "[" + ", ".join(out) + "]"
    try:
        return _int(operator.index(value))
    except TypeError:
        pass
    hint = ""
    if isinstance(value, (datetime.date, datetime.time)):
        hint = "; use str(value) or value.isoformat()"
    elif isinstance(value, (bytes, bytearray)):
        hint = "; decode it to a str first"
    raise TypeError(f"yamlkeep cannot write a {type(value).__name__}{hint}")


def _int(value: int) -> str:
    try:
        return int.__repr__(int(value))
    except ValueError as e:  # more digits than Python likes to print
        raise ValueError("the number has too many digits") from e


def _float(value: float) -> str:
    text = float.__repr__(value)
    if text in ("inf", "-inf", "nan"):
        return text.replace("inf", ".inf").replace("nan", ".nan")
    mantissa, e, exponent = text.partition("e")
    # YAML 1.1 readers take 1e+16 for a string, because it has no dot.
    return f"{mantissa}.0e{exponent}" if e and "." not in mantissa else text


def to_bytes(text: str) -> bytes:
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError as e:
        raise ValueError("the text has half of a surrogate pair, which UTF-8 cannot hold") from e


def loads(raw: bytes) -> Any:
    try:
        return json.loads(raw)
    except ValueError as e:  # Python refuses to read numbers with thousands of digits
        raise errors.LimitError(f"a number has too many digits for Python: {e}") from e


def decode(raw: bytes) -> Any:
    """Reads a value: `j` and JSON, or `t` and the tagged form for what JSON cannot hold."""
    value = loads(raw[1:])
    return untag(value) if raw[:1] == b"t" else value


def untag(value: Any) -> Any:
    if isinstance(value, list):
        return [untag(v) for v in value]
    if isinstance(value, dict):
        if "x" in value:
            return int(value["x"], 0)
        flat = value["m"]
        out = {}
        for i in range(0, len(flat), 2):
            key = key_of(flat[i])
            if key in out:
                raise errors.UnsupportedError(f"the key {key!r} is equal to another key for a Python dict, like 1 and true")
            out[key] = untag(flat[i + 1])
        return out
    return value


def key_of(value: Any) -> Any:
    """A mapping key as something that a dict can hold."""
    key = untag(value)
    if isinstance(key, list):
        return _freeze(key)
    if isinstance(key, dict):
        raise errors.UnsupportedError("a mapping is used as a key, and a Python dict cannot hold that")
    return key


def _freeze(value: Any) -> Any:
    if isinstance(value, list):
        return tuple(_freeze(v) for v in value)
    if isinstance(value, dict):
        raise errors.UnsupportedError("a mapping is used inside a key, and a Python dict cannot hold that")
    return value
