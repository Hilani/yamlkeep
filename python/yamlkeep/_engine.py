"""The only module that talks to the native library.

The pattern (handles instead of pointers, results fetched with a second call, traps turned into
errors) comes from bpypdf (BSD-3-Clause), see THIRD_PARTY.md.
"""

from __future__ import annotations

import ctypes as C
import os
import sys
import threading
from pathlib import Path
from typing import Any

from . import errors

ABI_VERSION = 1

_BUF = (C.c_char_p, C.c_size_t)
_h, _u32, _u64, _i64 = C.c_uint64, C.c_uint32, C.c_uint64, C.c_int64

_ERRORS: dict[int, type[errors.YamlKeepError]] = {
    -2: errors.YamlSyntaxError,
    -3: errors.LimitError,
    -4: errors.PathError,
    -5: errors.AmbiguousError,
    -6: errors.UnsupportedError,
    -7: errors.EditError,
    -8: errors.EngineError,
}

_SUFFIX = {"win32": "dll", "darwin": "dylib"}.get(sys.platform, "so")


def _load() -> C.CDLL:
    # Only the library inside the package is ever loaded: no environment variable and no search
    # path can put another one in its place.
    path = Path(__file__).with_name(f"libyamlkeep.{_SUFFIX}")
    if not path.exists():
        raise ImportError(f"{path.name} is missing. Install a wheel, or run `python tools/build.py` in a source checkout.")
    lib = C.CDLL(os.fspath(path))
    lib.yk_abi_version.argtypes, lib.yk_abi_version.restype = (), _u32
    if lib.yk_abi_version() != ABI_VERSION:
        raise ImportError(f"{path.name} does not fit this version of yamlkeep")
    signatures: tuple[tuple[str, tuple[Any, ...], Any], ...] = (
        ("yk_open", (*_BUF, C.POINTER(_u64), C.c_size_t, *_BUF, _u32), _h),
        ("yk_status", (_h,), _i64),
        ("yk_waiting", (_h,), _i64),
        ("yk_take", (_h, C.c_void_p, C.c_size_t), _i64),
        ("yk_close", (_h,), _u32),
        ("yk_text", (_h,), _i64),
        ("yk_docs", (_h,), _i64),
        ("yk_read", (_h, _u64, *_BUF, _u32), _i64),
        ("yk_edit", (_h, _u64, _u32, *_BUF, _u32), _i64),
        ("yk_insert", (_h, _u64, _i64, *_BUF, _u32), _i64),
        ("yk_events", (_h,), _i64),
        ("blood_last_trap_msg", (), C.c_char_p),
    )
    for name, args, result in signatures:
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = args, result
    return lib


_lib = _load()
_bytes_from_size = C.pythonapi.PyBytes_FromStringAndSize
_bytes_from_size.argtypes, _bytes_from_size.restype = (C.c_char_p, C.c_ssize_t), C.py_object
_bytes_address = C.pythonapi.PyBytes_AsString
_bytes_address.argtypes, _bytes_address.restype = (C.py_object,), C.c_void_p


def _trap() -> errors.EngineError:
    message = _lib.blood_last_trap_msg() or b"unknown trap"
    return errors.EngineError(
        f"the engine stopped: {message.decode('utf-8', 'replace')}. This is a bug in yamlkeep; please report it"
    )


class Text:
    """One open text in the engine. Calls from several threads wait for each other."""

    __slots__ = ("__weakref__", "_handle", "_lock", "_options")

    def __init__(self, data: bytes, limits: tuple[int, int, int, int], flags: int) -> None:
        self._handle = 0
        self._lock = threading.RLock()
        self._options = (limits, flags)
        # Random, so that nobody can prepare a file whose keys all collide in a hash table.
        seed = os.urandom(16)
        self._handle = _lib.yk_open(data, len(data), (_u64 * 4)(*limits), 4, seed, len(seed), flags)
        if not self._handle:
            raise _trap()
        status = _lib.yk_status(self._handle)
        if status:
            try:
                self._fail(status)
            except errors.YamlSyntaxError as e:
                line = data.split(b"\n", e.line or 1)[(e.line or 1) - 1 :][:1]
                if line and (b"{{" in line[0] or b"{%" in line[0]):
                    hint = f"{e.message}. This line has template code, and a template is only YAML after it is filled in"
                    raise errors.YamlSyntaxError(hint, e.line, e.column) from None
                raise
            finally:
                self.close()

    def _take(self) -> bytes:
        size = _lib.yk_waiting(self._handle)
        if size <= 0:
            return b""
        # Filled in place, so a large result is copied once and not twice.
        out: bytes = _bytes_from_size(None, size)
        if _lib.yk_take(self._handle, _bytes_address(out), size) != size + 1:
            raise _trap()
        return out

    def _fail(self, code: int) -> None:
        if code in (0, -1):
            self._handle = 0
            raise _trap() if code == 0 else errors.EngineError("this document is closed")
        line, column, message = self._take().decode("utf-8", "replace").split(":", 2)
        raise _ERRORS.get(code, errors.EngineError)(message, int(line) or None, int(column) or None)

    def _call(self, name: str, *args: Any) -> bytes:
        with self._lock:
            if not self._handle:
                raise errors.EngineError("this document is closed")
            code = getattr(_lib, name)(self._handle, *args)
            if code <= 0:
                self._fail(code)
            return self._take() if code > 1 else b""

    def text(self) -> bytes:
        return self._call("yk_text")

    def docs(self) -> int:
        return int(self._call("yk_docs"))

    def events(self) -> bytes:
        return self._call("yk_events")

    def read(self, doc: int, path: bytes, what: int) -> bytes:
        return self._call("yk_read", doc, path, len(path), what)

    def edit(self, doc: int, what: int, args: bytes, flags: int) -> bool:
        return self._call("yk_edit", doc, what, args, len(args), flags) == b"1"

    def insert(self, doc: int, index: int, args: bytes, flags: int) -> bool:
        return self._call("yk_insert", doc, index, args, len(args), flags) == b"1"

    def replace(self, data: bytes) -> None:
        """Goes back to another text."""
        other = Text(data, *self._options)
        with self._lock:
            self._handle, other._handle = other._handle, self._handle
        other.close()

    def close(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, 0
            if handle:
                _lib.yk_close(handle)

    def __del__(self) -> None:
        # At interpreter exit the globals may be gone already.
        if getattr(self, "_handle", 0) and _lib is not None:
            self.close()
