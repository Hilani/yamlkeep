"""Reading and replacing files safely, and diffs that cannot control a terminal."""

from __future__ import annotations

import contextlib
import difflib
import errno
import os
import pathlib
import stat
import tempfile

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


def replace(path: pathlib.Path, data: bytes, *, expect: bytes | None, break_hard_links: bool = False) -> None:
    """Puts `data` in place of a file in one step, or raises and leaves it as it was.

    With `expect`, the file must still hold these bytes."""
    # Following the link first keeps the link and replaces the file it points to.
    target = pathlib.Path(os.path.realpath(path))
    info: os.stat_result | None
    try:
        info = os.stat(target)
    except FileNotFoundError:
        if expect is not None:
            raise FileChangedError(f"{path} was deleted after it was loaded") from None
        info = None
    if info is not None:
        if not stat.S_ISREG(info.st_mode):
            raise SaveError(f"{path} is not a regular file")
        if info.st_nlink > 1 and not break_hard_links:
            raise SaveError(
                f"{path} has {info.st_nlink} hard links. Saving replaces the file, so the other names would keep the old text. "
                "Use break_hard_links=True (or --break-hard-links) if that is fine"
            )
        if not os.access(target, os.W_OK):
            raise SaveError(f"{path} is read-only")
    handle, name = tempfile.mkstemp(prefix=f".{target.name[:100]}.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(data)
            _copy_rights(info, target, f.fileno(), name)
            f.flush()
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


def _copy_rights(info: os.stat_result | None, target: pathlib.Path, fd: int, name: str) -> None:
    if info is None:
        # A new file gets the rights that open() would give it.
        mask = os.umask(0)
        os.umask(mask)
        mode = 0o666 & ~mask
    else:
        mode = stat.S_IMODE(info.st_mode)
        if hasattr(os, "fchown"):
            mine = os.fstat(fd)
            if (mine.st_uid, mine.st_gid) != (info.st_uid, info.st_gid):
                # Only root can give files away. When it does not work, the file belongs to who saved it.
                with contextlib.suppress(OSError):
                    os.fchown(fd, info.st_uid, info.st_gid)
        if hasattr(os, "listxattr"):
            with contextlib.suppress(OSError):
                for key in os.listxattr(target):
                    with contextlib.suppress(OSError):
                        os.setxattr(fd, key, os.getxattr(target, key))
    # After the owner, because a change of owner clears some bits.
    if hasattr(os, "fchmod"):
        os.fchmod(fd, mode)
    else:
        os.chmod(name, mode)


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


def visible(text: str) -> str:
    """Text without characters that could control a terminal or hide something in it."""
    return "".join(c if c == "\t" or c.isprintable() else _escape(c) for c in text)


def _escape(c: str) -> str:
    n = ord(c)
    return f"\\x{n:02x}" if n < 0x100 else f"\\u{n:04x}" if n < 0x10000 else f"\\U{n:08x}"


def _lines(data: bytes) -> list[str]:
    """Splits only at the line breaks of YAML, and shows a carriage return that a diff would hide."""
    text = data.decode("utf-8", "replace")
    out = text.split("\n")
    lines = [visible(line) + "\n" for line in out[:-1]]
    if out[-1]:
        lines.append(visible(out[-1]) + "\n\\ No newline at end of file\n")
    return lines


def diff(before: bytes, after: bytes, name: str, context: int = 3) -> str:
    if before == after:
        return ""
    name = visible(name)
    return "".join(difflib.unified_diff(_lines(before), _lines(after), f"a/{name}", f"b/{name}", n=context))
