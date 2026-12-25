"""Reading and replacing files safely, and diffs that cannot control a terminal."""

from __future__ import annotations

import contextlib
import difflib
import errno
import os
import pathlib
import secrets
import stat

from .errors import FileChangedError, LimitError, SaveError


def read(path: pathlib.Path, limit: int) -> bytes:
    """Reads a file, but never more than the limit, also when it is a pipe or a device."""
    with open(path, "rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise LimitError(f"{path} is larger than the limit of {limit} bytes")
    return data


def same_file(a: pathlib.Path, b: pathlib.Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def check(path: pathlib.Path, *, exists: bool, break_hard_links: bool = False) -> os.stat_result | None:
    """Raises when a file cannot be replaced, as far as one can tell without doing it."""
    target = os.path.realpath(path)
    try:
        info = os.stat(target)
    except FileNotFoundError:
        if exists:
            raise FileChangedError(f"{path} was deleted after it was loaded") from None
        return None
    if not stat.S_ISREG(info.st_mode):
        raise SaveError(f"{path} is not a regular file")
    if info.st_nlink > 1 and not break_hard_links:
        raise SaveError(
            f"{path} has {info.st_nlink} hard links. Saving replaces the file, so the other names would keep the old text. "
            "Use break_hard_links=True (or --break-hard-links) if that is fine"
        )
    if not os.access(target, os.W_OK):
        raise SaveError(f"{path} is read-only")
    if not os.access(os.path.dirname(target) or ".", os.W_OK | os.X_OK):
        raise SaveError(f"the folder of {path} is read-only, and saving needs to put a new file there")
    return info


def replace(path: pathlib.Path, data: bytes, *, expect: bytes | None, break_hard_links: bool = False) -> None:
    """Puts `data` in place of a file in one step, or raises and leaves it as it was.

    With `expect`, the file must still hold these bytes."""
    info = check(path, exists=expect is not None, break_hard_links=break_hard_links)
    # Following the link first keeps the link and replaces the file it points to.
    target = pathlib.Path(os.path.realpath(path))
    name = target.parent / f".yamlkeep-{secrets.token_hex(8)}.tmp"
    # Nobody else may read the copy before it has the rights of the original. A new file gets the
    # rights that the system gives to new files.
    fd = os.open(
        name,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0) | getattr(os, "O_CLOEXEC", 0),
        0o600 if info else 0o666,
    )
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            if info is not None:
                _copy_rights(info, target, f.fileno(), name)
            os.fsync(f.fileno())
        if expect is not None:
            # As late as possible, so the time in which a change could go unseen is short.
            try:
                now = target.read_bytes()
            except OSError as e:
                raise FileChangedError(f"{path} cannot be read any more: {e}") from e
            if now != expect:
                raise FileChangedError(f"{path} was changed by somebody else after it was loaded; load it again")
        os.replace(name, target)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(name)
        raise
    _sync_folder(target.parent)


def _copy_rights(info: os.stat_result, target: pathlib.Path, fd: int, name: pathlib.Path) -> None:
    mode = stat.S_IMODE(info.st_mode)
    if not hasattr(os, "fchown"):
        os.chmod(name, mode)
        return
    mine = os.fstat(fd)
    if mine.st_uid != info.st_uid:
        # Only root can give files away. When it does not work, the file belongs to who saved it.
        with contextlib.suppress(OSError):
            os.fchown(fd, info.st_uid, -1)
    if mine.st_gid != info.st_gid:
        try:
            os.fchown(fd, -1, info.st_gid)
        except OSError:
            # The file now belongs to another group, which gets no more than everybody has.
            mode = mode & ~0o070 | (mode & 0o007) << 3
    if hasattr(os, "listxattr"):
        with contextlib.suppress(OSError):
            for key in os.listxattr(target):
                with contextlib.suppress(OSError):
                    os.setxattr(fd, key, os.getxattr(target, key))
    # After the owner, because a change of owner clears some bits.
    os.fchmod(fd, mode)


def _sync_folder(folder: pathlib.Path) -> None:
    """Makes the new name survive a power cut. Not every system can do it, and then it is skipped."""
    if os.name != "posix":
        return
    try:
        fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError as e:
        if e.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EBADF, errno.EACCES):
            raise
    finally:
        os.close(fd)


# ---- Diffs -------------------------------------------------------------------------------------------


def visible(text: str) -> str:
    """Text without characters that could control a terminal or hide something in it."""
    return "".join(c if c == "\t" or c.isprintable() else _escape(c) for c in text)


def _escape(c: str) -> str:
    n = ord(c)
    return f"\\x{n:02x}" if n < 0x100 else f"\\u{n:04x}" if n < 0x10000 else f"\\U{n:08x}"


def _lines(data: bytes) -> list[str]:
    """Splits only at line feeds, so that a carriage return shows up instead of hiding."""
    text = data.decode("utf-8", "replace")
    out = text.split("\n")
    lines = [line + "\n" for line in out[:-1]]
    if out[-1]:
        lines.append(out[-1])
    return lines


Span = tuple[int, int, int, int]  # a[i:j] is replaced by b[k:l]


def _changes(a: list[str], b: list[str]) -> list[Span]:
    """The places where two texts differ.

    Edits are small, so after a difference the texts soon meet again. Looking for that place is much
    faster than a full comparison, which takes ten seconds for a file with many equal lines."""
    out: list[Span] = []
    i = k = 0
    n, m = len(a), len(b)
    tail = 0
    while tail < min(n, m) and a[n - 1 - tail] == b[m - 1 - tail]:
        tail += 1
    n, m = n - tail, m - tail
    while i < n or k < m:
        if i < n and k < m and a[i] == b[k]:
            i += 1
            k += 1
            continue
        j, last = _meet(a, b, i, k, n, m)
        # Within a small part, the usual comparison gives the shortest result.
        for tag, i1, i2, k1, k2 in difflib.SequenceMatcher(None, a[i:j], b[k:last], autojunk=False).get_opcodes():
            if tag != "equal":
                out.append((i + i1, i + i2, k + k1, k + k2))
        i, k = j, last
    return out


def _meet(a: list[str], b: list[str], i: int, k: int, n: int, m: int) -> tuple[int, int]:
    """The closest place behind `i` and `k` from which three lines are the same again."""
    for far in range(1, 400):
        for x in range(max(0, far - (m - k)), min(far, n - i) + 1):
            j, at = i + x, k + far - x
            if a[j : min(j + 3, n)] == b[at : min(at + 3, m)] and (j < n or at == m):
                return j, at
    return n, m


def diff(before: bytes, after: bytes, name: str, context: int = 3) -> str:
    """A unified diff, or an empty string when nothing changed."""
    if before == after:
        return ""
    a, b = _lines(before), _lines(after)
    groups: list[list[Span]] = []
    for span in _changes(a, b):
        if groups and span[0] - groups[-1][-1][1] <= 2 * context:
            groups[-1].append(span)
        else:
            groups.append([span])
    name = visible(name)
    out = [f"--- a/{name}\n", f"+++ b/{name}\n"]
    for group in groups:
        first, last = group[0], group[-1]
        start, end = max(first[0] - context, 0), min(last[1] + context, len(a))
        shift = first[2] - first[0]
        out.append(f"@@ -{_range(start, end)} +{_range(max(start + shift, 0), last[3] + end - last[1])} @@\n")
        at = start
        for i, j, k, end_b in group:
            out += [_show(" ", line) for line in a[at:i]]
            out += [_show("-", line) for line in a[i:j]]
            out += [_show("+", line) for line in b[k:end_b]]
            at = j
        out += [_show(" ", line) for line in a[at:end]]
    return "".join(out)


def _show(sign: str, line: str) -> str:
    return f"{sign}{visible(line[:-1])}\n" if line.endswith("\n") else f"{sign}{visible(line)}\n\\ No newline at end of file\n"


def _range(start: int, end: int) -> str:
    size = end - start
    return str(start + 1) if size == 1 else f"{start + 1 if size else start},{size}"
