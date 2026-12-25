"""Files, documents, and the mappings and lists in them."""

from __future__ import annotations

import os
import pathlib
from collections.abc import ItemsView, Iterable, Iterator, KeysView, Mapping, MutableMapping, MutableSequence, ValuesView
from typing import IO, Any, Literal, overload

from . import _engine, _save, _values
from ._path import Path, as_path, encode_path, starts_with
from .errors import AmbiguousError, EditError, PathError, StaleError, YamlKeepError

Shared = Literal["here", "everywhere"]
Duplicates = Literal["error", "first", "last"]

_VALUE, _BRIEF, _ITEMS, _TAG, _LINES, _END_COMMENT, _ABOVE_COMMENT, _RAW = range(8)
_SET, _DELETE, _RENAME, _COMMENT_END, _COMMENT_ABOVE, _KEY_BEFORE, _KEY_AFTER = range(7)
_SHARED = {None: 0, "here": 1, "everywhere": 2}
_CREATE, _EXACT, _COMMENTS = 4, 8, 16


def _shared(value: str | None) -> int:
    if value not in _SHARED:
        raise ValueError(f"shared must be 'here' or 'everywhere', not {value!r}")
    return _SHARED[value]


class _Raw(str):
    """Flow YAML that goes to the engine as it is. The command line uses it to keep `1.20` as typed."""

    __slots__ = ()


def _encode(value: Any) -> str:
    return str.__str__(value) if type(value) is _Raw else _values.encode(value)


class _Place:
    """Something with a path in a file. Everything that can be done at a path is defined here."""

    __slots__ = ()

    def _where(self) -> tuple[YamlFile, int, Path]:
        raise NotImplementedError

    # -- reading

    def _read(self, path: Path, what: int) -> bytes:
        file, doc, base = self._where()
        return file._text.read(doc, encode_path(base + path), what)

    def _get(self, path: Path) -> Any:
        file, doc, base = self._where()
        return file._wrap(doc, base + path, _values.loads(file._text.read(doc, encode_path(base + path), _BRIEF)))

    @overload
    def at(self, path: str | Iterable[Any]) -> Any: ...
    @overload
    def at(self, path: str | Iterable[Any], default: Any, /) -> Any: ...
    def at(self, path: str | Iterable[Any], *default: Any) -> Any:
        """The value at a path such as `"spec.containers[0].image"` or `("spec", "containers", 0)`.

        Gives a plain value, a `Map` or a `Seq`. Raises `PathError` when nothing is there, unless
        there is a default."""
        try:
            return self._get(as_path(path))
        except PathError:
            if default:
                return default[0]
            raise

    def to_python(self) -> Any:
        """The whole value as plain dicts, lists, strings, numbers, booleans and None.

        Aliases become copies, merge keys (`<<`) are resolved, and tags never build objects."""
        return _values.decode(self._read((), _VALUE))

    def tag(self, path: str | Iterable[Any] = ()) -> str | None:
        """The tag of a value, such as `!Ref` or `tag:yaml.org,2002:str`, or None."""
        return self._read(as_path(path), _TAG).decode() or None

    def source(self, path: str | Iterable[Any] = ()) -> str:
        """A single value as it is written, without its quotes: `1.20` where the number is 1.2."""
        return self._read(as_path(path), _RAW).decode("utf-8")

    def lines(self, path: str | Iterable[Any] = ()) -> tuple[int, int]:
        """The first and the last line of a value in the file, from 1."""
        first, last = _values.loads(self._read(as_path(path), _LINES))
        return first, last

    def comment(self, path: str | Iterable[Any], *, above: bool = False) -> str | None:
        """The comment at the end of the line of a value, or the lines above it. Without the `#`."""
        raw = self._read(as_path(path), _ABOVE_COMMENT if above else _END_COMMENT)
        return raw[1:].decode() if raw[:1] == b"1" else None

    # -- editing

    def _edit(self, path: Path, what: int, args: str, flags: int) -> bool:
        file, doc, base = self._where()
        full = encode_path(base + path)
        return file._changed(file._text.edit(doc, what, b"[" + full + _values.to_bytes(args) + b"]", flags))

    def set(self, path: str | Iterable[Any], value: Any, *, shared: Shared | None = None, create: bool = False) -> bool:
        """Sets the value at a path. Gives True when the text changed.

        A dict over a dict, or a list over a list, changes only what is different. `create` adds the
        mappings that are missing on the way. `shared` says what to do with a value that comes through
        an alias or a merge key: change it `"here"` only, or `"everywhere"`."""
        return self._set(as_path(path), value, _shared(shared) | (_CREATE if create else 0))

    def _set(self, path: Path, value: Any, flags: int) -> bool:
        file, doc, base = self._where()
        text = _encode(value)
        changed = self._edit(path, _SET, f", {text}", flags)
        if changed:
            file._log.append(("below", doc, base + path, {"{": Map, "[": Seq}.get(text[:1])))
        return changed

    def delete(self, path: str | Iterable[Any], *, comments: bool = False, shared: Literal["everywhere"] | None = None) -> None:
        """Deletes a key or a list item. With `comments`, the comment lines directly above it go too."""
        self._delete(as_path(path), _shared(shared) | (_COMMENTS if comments else 0))

    def _delete(self, path: Path, flags: int = 0) -> None:
        file, doc, base = self._where()
        path = file._positive(doc, base, path)
        self._edit(path, _DELETE, "", flags)
        file._log.append(("gone", doc, base + path, 0))

    def rename(self, path: str | Iterable[Any], key: Any, *, shared: Literal["everywhere"] | None = None) -> bool:
        """Gives the key at a path another name. It stays where it is. Gives True when it changed."""
        file, doc, base = self._where()
        steps = as_path(path)
        changed = self._edit(steps, _RENAME, f", {_encode(key)}", _shared(shared))
        if changed:
            file._log.append(("name", doc, base + steps, key))
        return changed

    def insert_at(
        self, path: str | Iterable[Any], index: int, value: Any, *, shared: Literal["everywhere"] | None = None
    ) -> None:
        """Inserts into the list at a path, like `list.insert`."""
        file, doc, base = self._where()
        full = base + as_path(path)
        args = b"[" + encode_path(full) + _values.to_bytes(f", {_encode(value)}") + b"]"
        if any(isinstance(entry[2], tuple) for entry in file._log) or file._views:
            size = len(_values.loads(file._text.read(doc, encode_path(full), _ITEMS)))
            at = max(index + size, 0) if index < 0 else min(index, size)
        else:
            at = index
        file._changed(file._text.insert(doc, max(min(index, 2**62), -(2**62)), args, _shared(shared)))
        file._log.append(("more", doc, full, at))

    def append(self, path: str | Iterable[Any], value: Any, *, shared: Literal["everywhere"] | None = None) -> None:
        """Adds an item at the end of the list at a path."""
        self.insert_at(path, 2**62, value, shared=shared)

    def insert_key(self, path: str | Iterable[Any], key: Any, value: Any, *, before: Any = None, after: Any = None) -> None:
        """Adds a new key to the mapping at a path, directly before or after another key of it."""
        if (before is None) == (after is None):
            raise TypeError("give either before= or after=")
        other = before if after is None else after
        self._edit(
            as_path(path),
            _KEY_BEFORE if after is None else _KEY_AFTER,
            f", {_encode(key)}, {_encode(value)}, {_encode(other)}",
            0,
        )

    def set_comment(self, path: str | Iterable[Any], text: str | None, *, above: bool = False) -> bool:
        """Sets the comment at the end of the line of a value, or the comment lines above it.

        None removes it. The `#` is added when the text has none. Gives True when the text changed."""
        if text is not None and not isinstance(text, str):
            raise TypeError("a comment is a str or None")
        return self._edit(as_path(path), _COMMENT_ABOVE if above else _COMMENT_END, f", {_encode(text)}", 0)


class _Node(_Place):
    """A mapping or a list in a document. It follows its value when other edits move it."""

    __slots__ = ("__weakref__", "_doc", "_far", "_file", "_seen", "_steps")

    def __init__(self, file: YamlFile, doc: int, path: Path, far: bool) -> None:
        self._file = file
        self._doc = doc
        self._steps: Path | None = path
        # Whether the path goes through an alias: then edits elsewhere can move it unseen.
        self._far = far
        self._seen = len(file._log)
        file._views = True

    def _where(self) -> tuple[YamlFile, int, Path]:
        log = self._file._log
        while self._steps is not None and self._seen < len(log):
            self._steps = _moved(self, self._steps, log[self._seen])
            self._seen += 1
        if self._steps is None:
            raise StaleError("this value was deleted or replaced; get it from the document again")
        return self._file, self._doc, self._steps

    def __eq__(self, other: object) -> bool:
        if isinstance(other, _Node):
            other = other.to_python()
        return bool(self.to_python() == other)

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        try:
            text = repr(self.to_python())
        except YamlKeepError as e:
            text = f"<{e}>"
        return f"{type(self).__name__}({text if len(text) < 200 else text[:200] + '...'})"

    def __reduce_ex__(self, protocol: Any) -> Any:
        raise TypeError(f"a {type(self).__name__} cannot be copied or pickled; use to_python()")


def _moved(node: _Node, path: Path, event: tuple[str, int, Path, Any]) -> Path | None:
    """The path of a value after an edit, or None when the value is gone."""
    what, where, at, detail = event
    if where != node._doc:
        return path
    n = len(at)
    far = node._far
    if what == "below":
        # A mapping that is set to a mapping is still the same place; everything inside it is new.
        gone = starts_with(path, at) and (len(path) > n or type(node) is not detail)
        return None if gone else path
    if what == "more":
        if len(path) > n and starts_with(path, at):
            i = path[n]
            return (*path[:n], i + 1, *path[n + 1 :]) if isinstance(i, int) and i >= detail else path
        return None if far and any(isinstance(s, int) for s in path) else path
    if starts_with(path, at):
        return None if what == "gone" else (*path[: n - 1], detail, *path[n:])
    if what == "gone" and isinstance(at[-1], int):
        if len(path) >= n and starts_with(path, at[:-1]):
            i = path[n - 1]
            return (*path[: n - 1], i - 1, *path[n:]) if isinstance(i, int) and i > at[-1] else path
        return None if far and any(isinstance(s, int) for s in path) else path
    return path


class _Items(ItemsView[Any, Any]):
    _mapping: Map

    def __iter__(self) -> Iterator[tuple[Any, Any]]:
        return iter(self._mapping._pairs())


class _Values(ValuesView[Any]):
    _mapping: Map

    def __iter__(self) -> Iterator[Any]:
        return iter([v for _, v in self._mapping._pairs()])


class Map(_Node, MutableMapping[Any, Any]):
    """A mapping in the file. It works like a dict, and every change goes into the text at once."""

    __slots__ = ()

    def _pairs(self) -> list[tuple[Any, Any]]:
        file, doc, base = self._where()
        out = []
        for key, *brief in _values.loads(file._text.read(doc, encode_path(base), _ITEMS)):
            name = _values.key_of(key)
            out.append((name, file._wrap(doc, (*base, name), brief)))
        return out

    def __getitem__(self, key: Any) -> Any:
        try:
            return self._get((key,))
        except PathError:
            raise KeyError(key) from None

    def __setitem__(self, key: Any, value: Any) -> None:
        self._set((key,), value, 0)

    def __delitem__(self, key: Any) -> None:
        try:
            self._delete((key,))
        except PathError:
            raise KeyError(key) from None

    def __iter__(self) -> Iterator[Any]:
        return iter([k for k, _ in self._pairs()])

    def __len__(self) -> int:
        return len(self._pairs())

    def __contains__(self, key: object) -> bool:
        try:
            self._read((key,), _LINES)
        except (PathError, TypeError):
            return False
        return True

    def keys(self) -> KeysView[Any]:
        return KeysView(self)

    def items(self) -> ItemsView[Any, Any]:
        return _Items(self)

    def values(self) -> ValuesView[Any]:
        return _Values(self)

    def clear(self) -> None:
        self._set((), {}, 0)


class Seq(_Node, MutableSequence[Any]):
    """A list in the file. It works like a list, and every change goes into the text at once."""

    __slots__ = ()

    def _all(self) -> list[Any]:
        file, doc, base = self._where()
        rows = _values.loads(file._text.read(doc, encode_path(base), _ITEMS))
        return [file._wrap(doc, (*base, i), brief) for i, (_, *brief) in enumerate(rows)]

    def _index(self, index: Any) -> int:
        i = index.__index__()
        if i < 0:
            i += len(self)
        if i < 0:
            raise IndexError("list index out of range")
        return int(i)

    def __getitem__(self, index: Any) -> Any:
        if isinstance(index, slice):
            return self._all()[index]
        try:
            return self._get((self._index(index),))
        except PathError:
            raise IndexError("list index out of range") from None

    def __setitem__(self, index: Any, value: Any) -> None:
        if isinstance(index, slice):
            whole = self.to_python()
            whole[index] = list(value)
            self._set((), whole, 0)
            return
        try:
            self._set((self._index(index),), value, 0)
        except PathError:
            raise IndexError("list assignment index out of range") from None

    def __delitem__(self, index: Any) -> None:
        if isinstance(index, slice):
            for i in sorted(range(len(self))[index], reverse=True):
                self._delete((i,))
            return
        try:
            self._delete((self._index(index),))
        except PathError:
            raise IndexError("list assignment index out of range") from None

    def __len__(self) -> int:
        return int(_values.loads(self._read((), _BRIEF))[1])

    def __iter__(self) -> Iterator[Any]:
        return iter(self._all())

    def __contains__(self, value: object) -> bool:
        return value in self._all()

    def insert(self, index: int, value: Any) -> None:
        self.insert_at((), index, value)

    def append(self, value: Any) -> None:  # type: ignore[override]
        self.insert_at((), 2**62, value)

    def clear(self) -> None:
        self._set((), [], 0)

    def reverse(self) -> None:
        self._set((), self.to_python()[::-1], 0)


class _Whole(_Place):
    """What a document and a file with one document have in common: they act like their root value."""

    __slots__ = ()

    @property
    def root(self) -> Any:
        """The root value: a `Map`, a `Seq` or a plain value."""
        return self._get(())

    @root.setter
    def root(self, value: Any) -> None:
        self._set((), value, 0)

    def __getitem__(self, key: Any) -> Any:
        return self.root[key]

    def __setitem__(self, key: Any, value: Any) -> None:
        file, doc, _ = self._where()
        if file._text.docs() <= doc:  # an empty file gets its first key
            self._set((key,), value, 0)
            return
        root = self.root
        if root is None:
            self._set((), {key: value}, 0)
            return
        root[key] = value

    def __delitem__(self, key: Any) -> None:
        del self.root[key]

    def __contains__(self, key: object) -> bool:
        return key in self.root

    def __iter__(self) -> Iterator[Any]:
        root: Iterable[Any] = self.root
        return iter(root)

    def __len__(self) -> int:
        return len(self.root)

    def get(self, key: Any, default: Any = None) -> Any:
        """Like `dict.get`, for a document that is a mapping."""
        root = self.root
        return root.get(key, default) if isinstance(root, Map) else default


class YamlDocument(_Whole):
    """One document of a file."""

    __slots__ = ("_file", "_number")

    def __init__(self, file: YamlFile, number: int) -> None:
        self._file = file
        self._number = number

    def _where(self) -> tuple[YamlFile, int, Path]:
        return self._file, self._number, ()

    def __repr__(self) -> str:
        return f"<YamlDocument {self._number} of {self._file!r}>"


class YamlFile(_Whole):
    """The text of a YAML file with one or more documents.

    A file with one document can be used like that document: `file["spec"]["replicas"] = 5`.
    With several, choose one from `documents`."""

    def __init__(
        self,
        text: str | bytes = "",
        *,
        duplicate_keys: Duplicates = "error",
        max_bytes: int = 64 * 1024 * 1024,
        max_depth: int = 100,
        max_nodes: int = 5_000_000,
        max_alias_nodes: int = 1_000_000,
        _loose: bool = False,
    ) -> None:
        if duplicate_keys not in ("error", "first", "last"):
            raise ValueError("duplicate_keys must be 'error', 'first' or 'last'")
        if min(max_bytes, max_depth, max_nodes, max_alias_nodes) < 0:
            raise ValueError("a limit cannot be negative")
        data = _values.to_bytes(text) if isinstance(text, str) else bytes(text)
        limits = tuple(min(n, 2**63) for n in (max_bytes, max_depth, max_nodes, max_alias_nodes))
        self._options = (limits, ("error", "first", "last").index(duplicate_keys) << 1 | _loose)
        self._text = _engine.Text(data, *self._options)  # type: ignore[arg-type]
        self._original = data
        #: Where the file was loaded from; None for text.
        self.path: pathlib.Path | None = None
        # Edits that can move or remove values that a `Map` or `Seq` points to.
        self._log: list[tuple[str, int, Path, Any]] = []
        self._views = False

    def _where(self) -> tuple[YamlFile, int, Path]:
        n = self._text.docs()
        if n > 1:
            raise AmbiguousError(f"this file has {n} documents; choose one from .documents")
        return self, 0, ()

    def _wrap(self, doc: int, path: Path, brief: list[Any]) -> Any:
        kind, value, *far = brief
        if kind == "s":
            return _values.untag(value)
        path = tuple(path)
        return (Map if kind == "m" else Seq)(self, doc, path, bool(far))

    def _positive(self, doc: int, base: Path, path: Path) -> Path:
        """Turns a last index that counts from the end into one that counts from the start."""
        if not path or type(path[-1]) is not int or path[-1] >= 0:
            return path
        kind, size, *_ = _values.loads(self._text.read(doc, encode_path(base + path[:-1]), _BRIEF))
        return (*path[:-1], path[-1] + size) if kind == "q" and path[-1] + size >= 0 else path

    def _changed(self, changed: bool) -> bool:
        return changed

    @property
    def documents(self) -> tuple[YamlDocument, ...]:
        """All documents of the file."""
        return tuple(YamlDocument(self, i) for i in range(self._text.docs()))

    @property
    def text(self) -> str:
        """The text with all edits."""
        return self._text.text().decode("utf-8")

    def to_bytes(self) -> bytes:
        """The text with all edits, as UTF-8."""
        return self._text.text()

    @property
    def changed(self) -> bool:
        """Whether the text is different from what was loaded or last saved."""
        return self._text.text() != self._original

    def diff(self, context: int = 3) -> str:
        """The change since loading or saving as a unified diff, or an empty string."""
        return _save.diff(self._original, self._text.text(), str(self.path or "text"), context)

    def save(self, path: str | os.PathLike[str] | None = None, *, break_hard_links: bool = False) -> bool:
        """Writes the text to the file it came from, or to another path. Gives False when nothing changed.

        The file is replaced in one step, so nobody ever sees half of it. It keeps its permissions.
        A symbolic link stays a link: the file it points to is replaced. Raises `FileChangedError`
        when the file changed since it was loaded."""
        data = self._text.text()
        if path is None:
            if self.path is None:
                raise EditError("this text did not come from a file; use save(path)")
            if data == self._original:
                return False
            _save.replace(self.path, data, expect=self._original, break_hard_links=break_hard_links)
        else:
            _save.replace(pathlib.Path(path), data, expect=None, break_hard_links=break_hard_links)
            if self.path is None:
                self.path = pathlib.Path(path)
            elif not _save.same_file(self.path, pathlib.Path(path)):
                return True
        self._original = data
        return True

    def copy(self) -> YamlFile:
        """An independent copy with the same text."""
        out = YamlFile.__new__(YamlFile)
        out._options = self._options
        out._text = _engine.Text(self._text.text(), *self._options)  # type: ignore[arg-type]
        out._original, out.path, out._log, out._views = self._original, self.path, [], False
        return out

    __copy__ = copy

    def __deepcopy__(self, memo: Any) -> YamlFile:
        return self.copy()

    def __reduce_ex__(self, protocol: Any) -> Any:
        raise TypeError("a YamlFile cannot be pickled; keep its text instead")

    def __str__(self) -> str:
        return self.text

    def __repr__(self) -> str:
        return f"<YamlFile {self.path if self.path else 'text'}>"


def load(source: str | os.PathLike[str] | IO[str] | IO[bytes], **options: Any) -> YamlFile:
    """Loads a file, by its path or from an open file object. See `YamlFile` for the options."""
    if isinstance(source, (str, os.PathLike)):
        path = pathlib.Path(source)
        data: str | bytes = _save.read(path, options.get("max_bytes", 64 * 1024 * 1024))
        out = YamlFile(data, **options)
        out.path = path
        return out
    return YamlFile(source.read(), **options)


def loads(text: str | bytes, **options: Any) -> YamlFile:
    """Loads text. See `YamlFile` for the options."""
    return YamlFile(text, **options)


def dumps(value: YamlFile | Mapping[Any, Any] | Iterable[Any] | float | None) -> str:
    """The text of a `YamlFile` with all edits, or new YAML text for a Python value."""
    if isinstance(value, YamlFile):
        return value.text
    out = YamlFile(max_bytes=2**30, max_depth=256, max_nodes=2**31)
    out._set((), value, 0)
    return out.text
