"""The command line: `yamlkeep get|set|delete|append`."""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from collections.abc import Callable, Sequence
from typing import Any

from . import _save
from ._document import _COMMENTS, _CREATE, _EXACT, Map, Seq, YamlDocument, YamlFile, _encode, _Raw, _shared, load
from ._path import Path, encode_path, parse_path
from ._version import __version__
from .errors import (
    AmbiguousError,
    EditError,
    EngineError,
    LimitError,
    PathError,
    UnsupportedError,
    YamlKeepError,
    YamlSyntaxError,
)

OK, DIFFERENT, USAGE, NOT_FOUND, REFUSED, INVALID, FILES, BUG = 0, 1, 2, 3, 4, 5, 6, 70

EPILOG = """\
A path looks like spec.containers[0].image. Quote keys that hold a dot: 'metadata.labels."app.io/name"'.
A lone dot is the whole document. FILE can be a pattern such as 'k8s/**/*.yaml', or - for standard input.
All files are read and edited first. When one fails, none is written.

exit status:
  0  done, or nothing to do
  1  --check: at least one file is not as asked
  2  wrong usage
  3  the path is not there
  4  refused, because the edit has more than one meaning or is not supported
  5  a file is not valid YAML, or is larger than a limit
  6  a file cannot be read or written
"""


def _parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        prog="yamlkeep",
        description="Read and change values in YAML files. Everything you do not change stays as it is, byte for byte.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    top.add_argument("--version", action="version", version=f"yamlkeep {__version__}")
    commands = top.add_subparsers(dest="command", required=True, metavar="COMMAND")

    where = argparse.ArgumentParser(add_help=False)
    where.add_argument("--doc", type=int, metavar="N", help="use document N of a file with several, counted from 0")
    where.add_argument(
        "--where",
        action="append",
        default=[],
        metavar="PATH=VALUE",
        help="use only documents that have this value, such as kind=Deployment; can be repeated",
    )
    where.add_argument("--all-docs", action="store_true", help="use every document of a file")
    where.add_argument(
        "--duplicates",
        choices=["error", "first", "last"],
        default="error",
        help="which one counts when a key is there twice (default: error)",
    )
    where.add_argument(
        "--max-bytes", type=int, default=64 * 1024 * 1024, metavar="N", help="largest file to read (default: 64 MiB)"
    )

    write = argparse.ArgumentParser(add_help=False)
    write.add_argument("-n", "--dry-run", action="store_true", help="print a diff and write nothing")
    write.add_argument("--check", action="store_true", help="write nothing, and exit with 1 when a file is not as asked")
    write.add_argument(
        "--shared",
        choices=["here", "everywhere"],
        help="for a value that comes through an alias or a merge key: change it only here, or everywhere it is used",
    )
    write.add_argument("--break-hard-links", action="store_true", help="also save files that have several hard links")

    value = argparse.ArgumentParser(add_help=False)
    kind = value.add_mutually_exclusive_group()
    kind.add_argument("--string", action="store_true", help="VALUE is a string, also when it looks like a number")
    kind.add_argument("--yaml", action="store_true", help="VALUE is YAML or JSON on one line, such as '{cpu: 2}'")

    get = commands.add_parser(
        "get",
        parents=[where],
        help="print a value",
        description="Prints the value at a path. Mappings and lists are printed as JSON.",
    )
    get.add_argument("path", metavar="PATH")
    get.add_argument("files", metavar="FILE", nargs="+")
    get.add_argument("--json", action="store_true", help="print strings and other single values as JSON too")
    get.add_argument("--default", metavar="TEXT", help="print this when the path is not there")

    put = commands.add_parser(
        "set",
        parents=[where, write, value],
        help="change a value",
        description="Sets the value at a path. A string stays a string: with version: '1.9', setting 1.10 writes '1.10'. "
        "Anything else is read as YAML, so 5 is a number and true is a boolean.",
    )
    put.add_argument("path", metavar="PATH")
    put.add_argument("value", metavar="VALUE")
    put.add_argument("files", metavar="FILE", nargs="+")
    put.add_argument(
        "-c", "--create", action="store_true", help="add the key, and mappings on the way to it, when they are missing"
    )

    delete = commands.add_parser(
        "delete", parents=[where, write], help="delete a key or a list item", description="Deletes a key or a list item."
    )
    delete.add_argument("path", metavar="PATH")
    delete.add_argument("files", metavar="FILE", nargs="+")
    delete.add_argument("--with-comments", action="store_true", help="also delete the comment lines directly above it")
    delete.add_argument("--missing-ok", action="store_true", help="it is fine when the path is not there")

    append = commands.add_parser(
        "append",
        parents=[where, write, value],
        help="add an item at the end of a list",
        description="Adds an item at the end of a list.",
    )
    append.add_argument("path", metavar="PATH")
    append.add_argument("value", metavar="VALUE")
    append.add_argument("files", metavar="FILE", nargs="+")
    append.add_argument("--unique", action="store_true", help="do nothing when the list already has this item")
    return top


def say(text: str) -> None:
    print(f"yamlkeep: {text}", file=sys.stderr)


def status_of(error: Exception) -> int:
    if isinstance(error, PathError):
        return NOT_FOUND
    if isinstance(error, (AmbiguousError, UnsupportedError, EditError)):
        return REFUSED
    if isinstance(error, (YamlSyntaxError, LimitError)):
        return INVALID
    if isinstance(error, EngineError):
        return BUG
    return FILES


def files_of(names: Sequence[str]) -> list[str]:
    """Expands patterns that the shell left alone. A name that exists is never a pattern."""
    out: list[str] = []
    for name in names:
        if name == "-" or os.path.lexists(name) or not glob.has_magic(name):
            found = [name]
        else:
            found = sorted(p for p in glob.glob(name, recursive=True) if os.path.isfile(p))
            if not found:
                raise FileNotFoundError(f"no file matches {name}")
        out += [n for n in found if n not in out]
    return out


# ---- Values ------------------------------------------------------------------------------------------


def typed(text: str) -> Any:
    """Text as YAML reads it, but only for single values. Numbers keep their digits: 1.20 stays 1.20."""
    if re.fullmatch(r"[\w.+~-]+", text):
        value = YamlFile(text).root if text not in ("---", "...") else text
        if not isinstance(value, (str, Map, Seq)):
            return _Raw(text)
    return text


def given(args: argparse.Namespace, current: Any) -> Any:
    """The value from the command line. `current` is what is there now, or None."""
    if args.string:
        return args.value
    if args.yaml:
        file = YamlFile(args.value)
        value = file.root if len(file.documents) == 1 else None
        if isinstance(value, (Map, Seq)):
            return value.to_python()
        return value if isinstance(value, str) else typed(args.value.strip())
    if isinstance(current, (Map, Seq)):
        raise EditError(
            f"{args.path!r} is a {'mapping' if isinstance(current, Map) else 'list'}; use --yaml or --string to replace all of it"
        )
    return args.value if isinstance(current, str) else typed(args.value)


def items_type(seq: Any) -> Any:
    """What a new item should be like: a string when all items are strings."""
    if not isinstance(seq, Seq):
        return None
    items = list(seq)
    return "" if items and all(isinstance(i, str) for i in items) else None


# ---- Documents ---------------------------------------------------------------------------------------


def text_of(value: Any) -> str:
    return "null" if value is None else str(value).lower() if isinstance(value, bool) else str(value)


def shown(doc: YamlDocument, path: Path, value: Any) -> str:
    """A single value for people and scripts. A number keeps its digits: 1.20 stays 1.20."""
    return doc.source(path) if isinstance(value, (int, float)) and not isinstance(value, bool) else text_of(value)


def chosen(file: YamlFile, args: argparse.Namespace) -> list[YamlDocument]:
    """The documents that the options pick."""
    docs = list(file.documents)
    if args.doc is not None:
        if not 0 <= args.doc < len(docs):
            raise PathError(f"there is no document {args.doc}; the file has {len(docs)}")
        docs = [docs[args.doc]]
    for condition in args.where:
        path, _, want = condition.partition("=")
        docs = [d for d in docs if matches(d, parse_path(path), want)]
    if len(docs) > 1 and not (args.where or args.all_docs or args.doc is not None):
        raise AmbiguousError(f"the file has {len(docs)} documents; choose with --doc, --where or --all-docs")
    return docs


def matches(doc: YamlDocument, path: Path, want: str) -> bool:
    value = doc.at(path, _MISSING)
    return value is not _MISSING and not isinstance(value, (Map, Seq)) and shown(doc, path, value) == want


_MISSING = object()


# ---- Commands ----------------------------------------------------------------------------------------


def edit_set(doc: YamlDocument, path: Path, args: argparse.Namespace) -> None:
    current = doc.at(path, _MISSING)
    if current is _MISSING and not args.create:
        doc.at(path)  # raises, and says which part is missing
    value = given(args, None if current is _MISSING else current)
    doc._set(path, value, _shared(args.shared) | _EXACT | (_CREATE if args.create else 0))


def edit_delete(doc: YamlDocument, path: Path, args: argparse.Namespace) -> None:
    if args.missing_ok and doc.at(path, _MISSING) is _MISSING:
        return
    doc._delete(path, _shared(args.shared) | (_COMMENTS if args.with_comments else 0))


def edit_append(doc: YamlDocument, path: Path, args: argparse.Namespace) -> None:
    seq = doc.at(path)
    if not isinstance(seq, Seq):
        raise EditError(f"{args.path!r} is not a list")
    value = given(args, items_type(seq))
    if args.unique:
        plain = YamlFile("[" + _encode(value) + "]").root[0]
        if any(item == plain and type(item) is type(plain) for item in seq):
            return
    doc.append(path, value, shared=args.shared)


def open_file(name: str, args: argparse.Namespace) -> YamlFile:
    if name == "-":
        data = sys.stdin.buffer.read(args.max_bytes + 1)
        return YamlFile(data, max_bytes=args.max_bytes, duplicate_keys=args.duplicates, _loose=True)
    return load(name, max_bytes=args.max_bytes, duplicate_keys=args.duplicates, _loose=True)


def report(name: str, error: Exception) -> int:
    label = "standard input" if name == "-" else _save.visible(name)
    if isinstance(error, YamlKeepError):
        place = f":{error.line}:{error.column}" if error.line else ""
        say(f"{label}{place}: {_save.visible(error.message)}")
    elif isinstance(error, OSError) and error.strerror:
        say(f"{label}: {error.strerror}")
    else:
        say(f"{label}: {_save.visible(str(error))}")
    return status_of(error)


def run_get(names: list[str], path: Path, args: argparse.Namespace) -> int:
    status = OK
    found = False
    for name in names:
        try:
            for doc in chosen(open_file(name, args), args):
                value = doc.at(path) if args.default is None else doc.at(path, _MISSING)
                found = True
                if value is _MISSING:
                    line = args.default
                elif isinstance(value, (Map, Seq)):
                    line = json.dumps(jsonable(value.to_python()), ensure_ascii=False)
                else:
                    line = json.dumps(value, ensure_ascii=False) if args.json else shown(doc, path, value)
                if sys.stdout.isatty():
                    # On a screen, text from the file must not be able to send control codes.
                    line = "\n".join(_save.visible(part) for part in line.split("\n"))
                prefix = f"{_save.visible(name)}: " if len(names) > 1 else ""
                print(prefix + line)
        except BrokenPipeError:
            raise
        except (YamlKeepError, OSError, ValueError) as e:
            status = status or report(name, e)
            found = True
    if not found:
        say("no document fits --where")
        return NOT_FOUND
    return status


def jsonable(value: Any) -> Any:
    """JSON has only strings as keys."""
    if isinstance(value, dict):
        return {k if isinstance(k, str) else text_of(k): jsonable(v) for k, v in value.items()}
    return [jsonable(v) for v in value] if isinstance(value, list) else value


def run_edit(
    names: list[str], path: Path, args: argparse.Namespace, edit: Callable[[YamlDocument, Path, argparse.Namespace], None]
) -> int:
    done: list[tuple[str, YamlFile]] = []
    status = OK
    found = False
    for name in names:
        try:
            file = open_file(name, args)
            docs = chosen(file, args)
            if not file.documents and not args.where and args.doc is None:
                docs = [YamlDocument(file, 0)]
            for doc in docs:
                found = True
                edit(doc, path, args)
            done.append((name, file))
        except (YamlKeepError, OSError, ValueError) as e:
            status = status or report(name, e)
    if status:
        if len(names) > 1:
            say("nothing was written")
        return status
    if not found:
        say("no document fits --where")
        return NOT_FOUND
    dry = args.dry_run or args.check
    different = 0
    for name, file in done:
        changed = file.changed
        different += changed
        if args.dry_run and changed:
            sys.stdout.write(file.diff())
        elif args.check and changed:
            say(f"{_save.visible(name)} is not as asked")
        elif name == "-" and not dry:
            sys.stdout.flush()
            sys.stdout.buffer.write(file.to_bytes())
        elif changed and not dry:
            try:
                file.save(break_hard_links=args.break_hard_links)
            except (YamlKeepError, OSError) as e:
                status = report(name, e)
                say("the files before this one are written, this one and the ones after it are not")
                return status
    return DIFFERENT if args.check and different else OK


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        path = parse_path(args.path)
        encode_path(path)
        for condition in args.where:
            if "=" not in condition:
                say(f"--where needs PATH=VALUE, not {condition!r}")
                return USAGE
            parse_path(condition.partition("=")[0])
    except (EditError, ValueError) as e:
        say(_save.visible(str(e)))
        return USAGE
    try:
        names = files_of(args.files)
        edits = {"set": edit_set, "delete": edit_delete, "append": edit_append}
        status = run_edit(names, path, args, edits[args.command]) if args.command in edits else run_get(names, path, args)
        sys.stdout.flush()
        return status
    except FileNotFoundError as e:
        say(_save.visible(str(e)))
        return FILES
    except BrokenPipeError:
        # Whoever reads our output has seen enough.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return OK
