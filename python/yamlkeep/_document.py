"""Files, documents, and the mappings and lists in them."""

from __future__ import annotations

import contextlib
import operator
import os
import pathlib
import threading
import weakref
from collections.abc import ItemsView, Iterable, Iterator, KeysView, Mapping, MutableMapping, MutableSequence, ValuesView
from typing import IO, TYPE_CHECKING, Any, Literal, NamedTuple, overload

from . import _engine, _save, _values
from ._path import Path, as_path, encode_path, plain_step, starts_with
from .errors import AmbiguousError, EditError, PathError, StaleError, YamlKeepError

Shared = Literal["here", "everywhere"]
Duplicates = Literal["error", "first", "last"]

_VALUE, _BRIEF, _ITEMS, _TAG, _LINES, _END_COMMENT, _ABOVE_COMMENT, _RAW, _WRITTEN, _FLOW = range(10)
_SET, _DELETE, _RENAME, _COMMENT_END, _COMMENT_ABOVE, _KEY_BEFORE, _KEY_AFTER = range(7)
_SHARED = {None: 0, "here": 1, "everywhere": 2}
_CREATE, _EXACT, _COMMENTS = 4, 8, 16
# An index behind the end of every list.
_END = 2**62


def _shared(value: str | None) -> int:
    if value not in _SHARED:
        raise ValueError(f"shared must be 'here' or 'everywhere', not {value!r}")
    return _SHARED[value]


class _Raw(str):
    """Flow YAML that goes to the engine as it is. The command line uses it to keep `1.20` as typed."""

    __slots__ = ()


def _encode(value: Any) -> str:
    return _values.encode(value, special=_special)


def _special(value: Any) -> str | None:
    """Values that are flow YAML already, or come from a file and keep the way they are written."""
    if type(value) is _Raw:
        return str.__str__(value)
    return value._flow() if isinstance(value, _Place) else None


class _Event(NamedTuple):
    """An edit that can move or remove values that a `Map` or `Seq` stands for."""

    what: str  # "set", "changed", "key gone", "renamed", "item gone" or "item added"
    doc: int
    path: Path
    detail: Any
    far: bool  # whether the path went through an alias, so that other paths lead to the same place


class _Place:
    """Something with a path in a file. Everything that can be done at a path is defined here."""

    __slots__ = ()

    def _owner(self) -> YamlFile:
        raise NotImplementedError

    def _where(self) -> tuple[YamlFile, int, Path]:
        """File, document number and path. Call it with the lock of the file held."""
        raise NotImplementedError

    def _full(self, path: Path) -> tuple[YamlFile, int, Path]:
        """The exact path from the root of the document, with plain keys and indexes from the start."""
        file, doc, base = self._where()
        return file, doc, file._exact(doc, base, path)

    # -- reading

    def _read(self, path: Path, what: int) -> bytes:
        with self._owner()._lock:
            file, doc, full = self._full(path)
            return file._text.read(doc, encode_path(full), what)

    def _get(self, path: Path) -> Any:
        with self._owner()._lock:
            file, doc, full = self._full(path)
            return file._wrap(doc, full, _values.loads(file._text.read(doc, encode_path(full), _BRIEF)))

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

    def _flow(self) -> str:
        return self._read((), _FLOW).decode("utf-8")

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
        file, doc, full = self._full(path)
        return file._text.edit(doc, what, b"[" + encode_path(full) + _values.to_bytes(args) + b"]", flags)

    def set(self, path: str | Iterable[Any], value: Any, *, shared: Shared | None = None, create: bool = False) -> bool:
        """Sets the value at a path. Gives True when the text changed.

        A dict over a dict, or a list over a list, changes only what is different. `create` adds the
        mappings that are missing on the way. `shared` says what to do with a value that comes through
        an alias or a merge key: change it `"here"` only, or `"everywhere"`."""
        return self._set(as_path(path), value, _shared(shared) | (_CREATE if create else 0))

    def _set(self, path: Path, value: Any, flags: int) -> bool:
        text = _encode(value)
        with self._owner()._lock:
            file, doc, full = self._full(path)
            old = file._remember(doc, full)
            changed = self._edit(path, _SET, f", {text}", flags)
            if changed:
                # `del x[:]` changes the list that `x` stands for. `file["x"] = []` puts another one there.
                own = not path and isinstance(self, _Node)
                file._happened("changed" if own else "set", doc, full, old)
            return changed

    def delete(self, path: str | Iterable[Any], *, comments: bool = False, shared: Shared | None = None) -> None:
        """Deletes a key or a list item. With `comments`, the comment lines directly above it go too.

        When a key also comes in through `<<`, deleting it brings that value back, so it takes
        `shared="here"` to say that this is meant."""
        self._delete(as_path(path), _shared(shared) | (_COMMENTS if comments else 0))

    def _delete(self, path: Path, flags: int = 0) -> None:
        with self._owner()._lock:
            file, doc, full = self._full(path)
            in_list = bool(full) and type(full[-1]) is int and file._kind(doc, full[:-1]) == "q"
            old = file._remember(doc, full)
            self._edit(path, _DELETE, "", flags)
            file._happened("item gone" if in_list else "key gone", doc, full, old)

    def rename(self, path: str | Iterable[Any], key: Any, *, shared: Shared | None = None) -> bool:
        """Gives the key at a path another name. It stays where it is. Gives True when it changed."""
        steps = as_path(path)
        with self._owner()._lock:
            file, doc, full = self._full(steps)
            changed = self._edit(steps, _RENAME, f", {_encode(key)}", _shared(shared))
            if changed:
                file._happened("renamed", doc, full, plain_step(key))
            return changed

    def insert_at(
        self, path: str | Iterable[Any], index: int, value: Any, *, shared: Literal["everywhere"] | None = None
    ) -> None:
        """Inserts into the list at a path, like `list.insert`."""
        text = _encode(value)
        index = max(min(operator.index(index), _END), -_END)
        with self._owner()._lock:
            file, doc, full = self._full(as_path(path))
            args = b"[" + encode_path(full) + _values.to_bytes(f", {text}") + b"]"
            size = 0
            if file._nodes:
                kind, size, *_ = _values.loads(file._text.read(doc, encode_path(full), _BRIEF))
                size = size if kind == "q" else 0
            file._text.insert(doc, index, args, _shared(shared))
            file._happened("item added", doc, full, max(index + size, 0) if index < 0 else min(index, size))

    def append(self, path: str | Iterable[Any], value: Any, *, shared: Literal["everywhere"] | None = None) -> None:
        """Adds an item at the end of the list at a path."""
        self.insert_at(path, _END, value, shared=shared)

    def insert_key(self, path: str | Iterable[Any], key: Any, value: Any, *, before: Any = None, after: Any = None) -> None:
        """Adds a new key to the mapping at a path, directly before or after another key of it."""
        if (before is None) == (after is None):
            raise TypeError("give either before= or after=")
        other = before if after is None else after
        args = f", {_encode(key)}, {_encode(value)}, {_encode(other)}"
        with self._owner()._lock:
            self._edit(as_path(path), _KEY_BEFORE if after is None else _KEY_AFTER, args, 0)

    def set_comment(self, path: str | Iterable[Any], text: str | None, *, above: bool = False) -> bool:
        """Sets the comment at the end of the line of a value, or the comment lines above it.

        None removes it. The `#` is added when the text has none. Gives True when the text changed."""
        if text is not None and not isinstance(text, str):
            raise TypeError("a comment is a str or None")
        with self._owner()._lock:
            return self._edit(as_path(path), _COMMENT_ABOVE if above else _COMMENT_END, f", {_encode(text)}", 0)


class _Node(_Place):
    """A mapping or a list in a document. It follows its value when other edits move it."""

    __slots__ = ("__weakref__", "_doc", "_far", "_file", "_left", "_seen", "_steps")

    def __init__(self, file: YamlFile, doc: int, path: Path, far: bool) -> None:
        self._file = file
        self._doc = doc
        self._steps: Path | None = path
        # Whether the path goes through an alias: then edits elsewhere can move it unseen.
        self._far = far
        if not file._nodes:
            file._log.clear()  # nobody needs the old edits any more
        self._seen = len(file._log)
        # What it was when something else took its place, and where in it.
        self._left: tuple[_Old, Path] | None = None
        file._nodes[id(self)] = self

    def _owner(self) -> YamlFile:
        return self._file

    def _follow(self) -> None:
        log = self._file._log
        while self._steps is not None and self._seen < len(log):
            event = log[self._seen]
            steps = _moved(self, self._steps, event)
            if steps is None and isinstance(event.detail, _Old) and starts_with(self._steps, event.path):
                self._left = event.detail, self._steps[len(event.path) :]
            self._steps = steps
            self._seen += 1

    def _flow(self) -> str:
        with self._file._lock:
            self._follow()
            if self._steps is None and self._left is not None:
                # `a, b = b, a`: the value is not in the file any more, but it can go to another place.
                old, path = self._left
                return old.flow(path)
            return super()._flow()

    def _where(self) -> tuple[YamlFile, int, Path]:
        self._follow()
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


def _moved(node: _Node, path: Path, event: _Event) -> Path | None:
    """The path of a value after an edit, or None when the value is gone or cannot be followed."""
    what, doc, at, detail, far = event
    if doc != node._doc:
        return path
    n = len(at)
    if what in ("set", "changed"):
        # Another value took the place of this one, or of one around it.
        return None if starts_with(path, at) and (len(path) > n or what == "set") else path
    if what in ("key gone", "renamed"):
        if not starts_with(path, at):
            return path
        return None if what == "key gone" else (*path[: n - 1], detail, *path[n:])
    # A list got longer or shorter, and the items behind the place have a new index.
    n = n if what == "item added" else n - 1
    if len(path) > n and starts_with(path, at[:n]):
        i = path[n]
        if what == "item added":
            return (*path[:n], i + 1, *path[n + 1 :]) if i >= detail else path
        return None if i == at[n] else (*path[:n], i - 1, *path[n + 1 :]) if i > at[n] else path
    # The same list can have other paths through an alias. Better no answer than a wrong one.
    return None if (node._far or far) and any(type(step) is int for step in path) else path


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
        with self._file._lock:
            file, doc, base = self._where()
            out = []
            for key, *brief in _values.loads(file._text.read(doc, encode_path(base), _ITEMS)):
                name = _values.key_of(key)
                if isinstance(name, tuple) and brief[0] != "s":
                    # A path cannot lead through a list that is used as a key.
                    out.append((name, self.to_python()[name]))
                else:
                    out.append((name, file._wrap(doc, (*base, name), brief)))
            return out

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, tuple):
            return dict(self._pairs())[key]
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
        if isinstance(key, tuple):
            return key in [k for k, _ in self._pairs()]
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

    @overload
    def pop(self, key: Any, /) -> Any: ...
    @overload
    def pop(self, key: Any, /, default: Any) -> Any: ...
    def pop(self, key: Any, /, *default: Any, **named: Any) -> Any:
        """Like `dict.pop`. A mapping or list comes back as plain data, because it is not in the file any more."""
        if named.keys() - {"default"} or len(default) + len(named) > 1:
            raise TypeError("pop() takes a key and at most one default")
        with self._file._lock:
            try:
                value = _plain(self[key])
            except KeyError:
                for value in (*default, *named.values()):
                    return value
                raise
            del self[key]
            return value

    def popitem(self) -> tuple[Any, Any]:
        """Removes the last pair, like `dict.popitem`."""
        with self._file._lock:
            pairs = self._pairs()
            if not pairs:
                raise KeyError("popitem(): the mapping is empty")
            key, value = pairs[-1][0], _plain(pairs[-1][1])
            del self[key]
            return key, value

    def setdefault(self, key: Any, default: Any = None) -> Any:
        """Like `dict.setdefault`. Gives the value in the file, so changes to it are kept."""
        with self._file._lock:
            if key not in self:
                self[key] = default
            return self[key]

    def update(self, *args: Any, **named: Any) -> None:
        """Like `dict.update`. All or nothing."""
        new = [(key, _Raw(_encode(value))) for key, value in dict(*args, **named).items()]
        with self._file._all_or_nothing():
            for key, value in new:
                self[key] = value

    def __ior__(self, other: Any) -> Map:
        self.update(other)
        return self

    def clear(self) -> None:
        self._set((), {}, 0)


class Seq(_Node, MutableSequence[Any]):
    """A list in the file. It works like a list, and every change goes into the text at once."""

    __slots__ = ()

    def _all(self) -> list[Any]:
        with self._file._lock:
            file, doc, base = self._where()
            rows = _values.loads(file._text.read(doc, encode_path(base), _ITEMS))
            return [file._wrap(doc, (*base, i), brief) for i, (_, *brief) in enumerate(rows)]

    def _flows(self) -> list[Any]:
        """The items as they are written, for putting them back in another order."""
        return [_Raw(self._read((i,), _FLOW).decode("utf-8")) for i in range(len(self))]

    def __getitem__(self, index: Any) -> Any:
        if isinstance(index, slice):
            return self._all()[index]
        try:
            return self._get((operator.index(index),))
        except PathError:
            raise IndexError("list index out of range") from None

    def __setitem__(self, index: Any, value: Any) -> None:
        if isinstance(index, slice):
            with self._file._lock:
                whole = self._flows()
                whole[index] = [_Raw(_encode(v)) for v in value]
                self._set((), whole, 0)
            return
        try:
            self._set((operator.index(index),), value, 0)
        except PathError:
            raise IndexError("list assignment index out of range") from None

    def __delitem__(self, index: Any) -> None:
        if isinstance(index, slice):
            with self._file._all_or_nothing():
                for i in sorted(range(len(self))[index], reverse=True):
                    self._delete((i,))
            return
        try:
            self._delete((operator.index(index),))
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
        self.insert_at((), _END, value)

    def extend(self, values: Iterable[Any]) -> None:
        """Like `list.extend`. All or nothing."""
        new = [_Raw(_encode(value)) for value in values]
        with self._file._all_or_nothing():
            for value in new:
                self.append(value)

    def pop(self, index: int = -1) -> Any:
        """Like `list.pop`. A mapping or list comes back as plain data, because it is not in the file any more."""
        with self._file._lock:
            value = _plain(self[index])
            del self[index]
            return value

    def clear(self) -> None:
        self._set((), [], 0)

    def reverse(self) -> None:
        """Like `list.reverse`. Comments do not move with their items."""
        with self._file._lock:
            self._set((), self._flows()[::-1], 0)


def _plain(value: Any) -> Any:
    return value.to_python() if isinstance(value, _Node) else value


class _Old:
    """A value that something else took the place of. It is read only when somebody needs it."""

    __slots__ = ("_file", "_text")

    def __init__(self, text: str) -> None:
        self._text = text
        self._file: YamlFile | None = None

    def flow(self, path: Path) -> str:
        if not path:
            return self._text
        if self._file is None:
            self._file = YamlFile(self._text, max_bytes=2**30, max_depth=200, max_nodes=2**31)
        return self._file._read(path, _FLOW).decode("utf-8")


class _Whole(_Place):
    """What a document and a file with one document have in common: they act like their root value."""

    __slots__ = ()

    @property
    def root(self) -> Any:
        """The root value: a `Map`, a `Seq` or a plain value. None when there is nothing in the text."""
        with self._owner()._lock:
            file, doc, _ = self._where()
            return None if file._text.docs() == 0 and doc == 0 else self._get(())

    @root.setter
    def root(self, value: Any) -> None:
        self._set((), value, 0)

    def to_python(self) -> Any:
        """The whole document as plain dicts, lists, strings, numbers, booleans and None. See `Map.to_python`."""
        with self._owner()._lock:
            file, doc, _ = self._where()
            return None if file._text.docs() == 0 and doc == 0 else super().to_python()

    def _box(self) -> Any:
        """The root as something to look into. An empty document counts as an empty mapping."""
        root = self.root
        return {} if root is None else root

    def __getitem__(self, key: Any) -> Any:
        return self._box()[key]

    def __setitem__(self, key: Any, value: Any) -> None:
        with self._owner()._lock:
            file, doc, _ = self._where()
            if file._text.docs() <= doc:  # an empty file gets its first key
                self._set((key,), value, 0)
            elif self.root is None:
                self._set((), {key: value}, 0)
            else:
                self.root[key] = value

    def __delitem__(self, key: Any) -> None:
        del self._box()[key]

    def __contains__(self, key: object) -> bool:
        return key in self._box()

    def __iter__(self) -> Iterator[Any]:
        root: Iterable[Any] = self._box()
        return iter(root)

    def __len__(self) -> int:
        return len(self._box())

    def __bool__(self) -> bool:
        return True

    def get(self, key: Any, default: Any = None) -> Any:
        """Like `dict.get`, for a document that is a mapping."""
        root = self.root
        return root.get(key, default) if isinstance(root, Map) else default

    def keys(self) -> KeysView[Any]:
        """Like `dict.keys`, for a document that is a mapping."""
        return self._map().keys()

    def items(self) -> ItemsView[Any, Any]:
        """Like `dict.items`, for a document that is a mapping."""
        return self._map().items()

    def values(self) -> ValuesView[Any]:
        """Like `dict.values`, for a document that is a mapping."""
        return self._map().values()

    def _map(self) -> Mapping[Any, Any]:
        root = self._box()
        if isinstance(root, Mapping):
            return root
        raise EditError("this document is not a mapping")

    def _flow(self) -> str:
        with self._owner()._lock:
            file, doc, _ = self._where()
            return "null" if file._text.docs() == 0 and doc == 0 else super()._flow()


class YamlDocument(_Whole):
    """One document of a file."""

    __slots__ = ("_file", "_number")

    def __init__(self, file: YamlFile, number: int) -> None:
        self._file = file
        self._number = number

    def _owner(self) -> YamlFile:
        return self._file

    def _where(self) -> tuple[YamlFile, int, Path]:
        return self._file, self._number, ()

    def __repr__(self) -> str:
        return f"<YamlDocument {self._number} of {self._file!r}>"


class YamlFile(_Whole):
    """The text of a YAML file with one or more documents.

    A file with one document can be used like that document: `file["spec"]["replicas"] = 5`.
    With several, choose one from `documents`.

    `duplicate_keys` says what happens when a key is there twice: `"error"` loads the file and refuses to
    read or edit that key, `"first"` and `"last"` choose one. The limits stop texts that are too large, too
    deep, or whose aliases stand for too much; `max_depth` goes up to 200."""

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
        self._start()

    def _start(self) -> None:
        # One edit is several steps, and other threads must see all of them or none.
        self._lock = threading.RLock()
        self._log: list[_Event] = []
        # Every `Map` and `Seq` that is still in use. Only they need the log.
        self._nodes: weakref.WeakValueDictionary[int, _Node] = weakref.WeakValueDictionary()
        self._place: pathlib.Path | None = None

    def _owner(self) -> YamlFile:
        return self

    def _where(self) -> tuple[YamlFile, int, Path]:
        n = self._text.docs()
        if n > 1:
            raise AmbiguousError(f"this file has {n} documents; choose one from .documents")
        return self, 0, ()

    def _wrap(self, doc: int, path: Path, brief: list[Any]) -> Any:
        kind, value, *far = brief
        if kind == "s":
            return _values.untag(value)
        return (Map if kind == "m" else Seq)(self, doc, path, bool(far))

    def _kind(self, doc: int, path: Path) -> str:
        return str(_values.loads(self._text.read(doc, encode_path(path), _BRIEF))[0])

    def _exact(self, doc: int, base: Path, path: Path) -> Path:
        """Joins two paths. Keys become plain values, and indexes from the end count from the start."""
        out = base
        for step in path:
            exact = plain_step(step)
            if type(exact) is int and exact < 0:
                try:
                    kind, size, *_ = _values.loads(self._text.read(doc, encode_path(out), _BRIEF))
                except PathError:  # the engine says it better
                    kind, size = "", 0
                if kind == "q":
                    if exact + size < 0:
                        raise PathError(f"there is no item {exact} in a list of {size}")
                    exact += size
            out = (*out, exact)
        return out

    def _remember(self, doc: int, path: Path) -> _Old | None:
        """The value at a path before it is replaced, if a `Map` or `Seq` may stand for it."""
        if not self._nodes:
            return None
        try:
            if self._kind(doc, path) == "s":
                return None
            return _Old(self._text.read(doc, encode_path(path), _FLOW).decode("utf-8"))
        except YamlKeepError:  # nothing is there yet, or a copy would lose a tag
            return None

    def _happened(self, what: str, doc: int, path: Path, detail: Any) -> None:
        """Notes an edit for the values that point into this file."""
        if not self._nodes:
            self._log.clear()
            return
        far = False
        if what.startswith("item"):
            parent = path if what == "item added" else path[:-1]
            far = len(_values.loads(self._text.read(doc, encode_path(parent), _BRIEF))) > 2
        self._log.append(_Event(what, doc, path, detail, far))

    @contextlib.contextmanager
    def _all_or_nothing(self) -> Iterator[None]:
        """Several edits that count as one: when one fails, all are undone."""
        with self._lock:
            before, seen = self._text.text(), len(self._log)
            try:
                yield
            except BaseException:
                if self._text.text() != before:
                    self._text.replace(before)
                    # Values that were looked at in between have moved, and cannot be moved back.
                    for n in range(self._text.docs() if len(self._log) > seen else 0):
                        self._log.append(_Event("set", n, (), None, False))
                raise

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
        with self._lock:
            data = self._text.text()
            own = self._place
            if path is None:
                if own is None:
                    raise EditError("this text did not come from a file; use save(path)")
                if data == self._original:
                    return False
                target = own
            else:
                target = pathlib.Path(path).absolute()
            home = own is not None and (path is None or _save.same_file(own, target))
            _save.replace(target, data, expect=self._original if home else None, break_hard_links=break_hard_links)
            if own is None:
                self.path, self._place = pathlib.Path(path or target), target
                home = True
            if home:
                self._original = data
            return True

    def copy(self) -> YamlFile:
        """An independent copy with the same text."""
        out = YamlFile.__new__(YamlFile)
        out._options = self._options
        out._text = _engine.Text(self._text.text(), *self._options)  # type: ignore[arg-type]
        out._start()
        out._original, out.path, out._place = self._original, self.path, self._place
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


if TYPE_CHECKING:
    from typing_extensions import TypedDict, Unpack

    class _Options(TypedDict, total=False):
        duplicate_keys: Duplicates
        max_bytes: int
        max_depth: int
        max_nodes: int
        max_alias_nodes: int
        _loose: bool


def load(source: str | os.PathLike[str] | IO[str] | IO[bytes], **options: Unpack[_Options]) -> YamlFile:
    """Loads a file, by its path or from an open file object. See `YamlFile` for the options."""
    if isinstance(source, (str, os.PathLike)):
        path = pathlib.Path(source)
        data: str | bytes = _save.read(path, options.get("max_bytes", 64 * 1024 * 1024))
        out = YamlFile(data, **options)
        # The absolute path is for saving, in case the working directory changes.
        out.path, out._place = path, path.absolute()
        return out
    data = source.read()
    if isinstance(data, str) and "\r" not in data and "\r" in str(getattr(source, "newlines", None) or ""):
        raise EditError("this file was opened in text mode, which changed its line breaks; open it with 'rb' or give its path")
    return YamlFile(data, **options)


def loads(text: str | bytes, **options: Unpack[_Options]) -> YamlFile:
    """Loads text. See `YamlFile` for the options."""
    return YamlFile(text, **options)


def dumps(value: YamlFile | Mapping[Any, Any] | Iterable[Any] | float | None) -> str:
    """The text of a `YamlFile` with all edits, or new YAML text for a Python value."""
    if isinstance(value, YamlFile):
        return value.text
    out = YamlFile(max_bytes=2**30, max_depth=200, max_nodes=2**31)
    out._set((), value, 0)
    return out.text
