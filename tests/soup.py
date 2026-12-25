"""Random text made of pieces that mean something in YAML, and random edits on it.

Unlike `gen.py`, most of these texts are strange or broken. An edit may be refused, but the engine must
never stop, never change other data, and never report a bug in itself."""

from __future__ import annotations

import copy
import random
from collections.abc import Callable
from typing import Any

import gen
import model
import yamlkeep
from model import read, same

PIECES = [
    "a",
    "b: ",
    ": ",
    "- ",
    "\n",
    "\n",
    "\n  ",
    "\n    ",
    " ",
    "  ",
    "#",
    " # c\n",
    "[",
    "]",
    "{",
    "}",
    ", ",
    "'",
    '"',
    "\\",
    "|\n",
    ">-\n",
    "|2+\n",
    "&x ",
    "*x",
    "!t ",
    "? ",
    "---\n",
    "...\n",
    "\t",
    "\r\n",
    "é",
    "1",
    "%",
    "\\n",
    "<<: ",
    "!!str ",
    "'x'",
    '"y"',
    "a: 1\n",
    "- b\n",
    "\ufeff",
    "|",
    ">",
    "\r",
    "[a]",
    "{a: 1}",
    "a:\n",
    "\n- ",
    "\n  - ",
    "c:\n    d: 2\n",
]


def text(r: random.Random) -> str:
    return "".join(r.choice(PIECES) for _ in range(r.randrange(1, 14)))


def knots(r: random.Random) -> str:
    """Brackets full of anchors, aliases and merge keys, also as keys and around themselves."""

    def node(depth: int) -> str:
        x = r.random()
        if x < 0.35:
            return "*" + r.choice("abc") + " "
        mark = "&" + r.choice("abc") + " " if r.random() < 0.4 else ""
        if x < 0.6 or depth > 4:
            return mark + r.choice(["1", "x", "'y'", "yes", "{}", "[]", "!t z"])
        if x < 0.75:
            return mark + "[" + ", ".join(node(depth + 1) for _ in range(r.randrange(1, 4))) + "]"
        pairs = []
        for i in range(r.choice([1, 2, 2, 3, 10])):
            key = r.choice(["<<", "<<", f"k{i}", f"k{i}", "k0", f"? {node(depth + 1)}"])
            pairs.append(f"{key} : {node(depth + 1)}")
        return mark + "{" + ", ".join(pairs) + "}"

    lines = [f"- {node(0)}\n" for _ in range(r.randrange(1, 5))]
    return "".join(lines)


def edit(r: random.Random, file: yamlkeep.YamlFile) -> tuple[str, Callable[[], Any]] | None:
    """One random edit: a description, and a function that does it."""
    docs = file.documents
    if not docs:
        return "first", lambda: file.set((), 1)
    doc = r.choice(docs)
    try:
        data = doc.to_python()
    except yamlkeep.YamlKeepError:
        return None
    path = r.choice(gen.paths(data))
    value = gen.value(r)
    shared = r.choice([None, "here", "everywhere"])
    both = r.choice([None, "everywhere"])
    where = r.random() < 0.5
    key = r.choice(gen.KEYS)
    whole = copy.deepcopy(data)
    for _ in range(r.randrange(1, 4)):
        spot = r.choice(gen.paths(whole))
        whole = (
            model.apply(whole, spot, r.choice(["set", "delete"]) if spot else "set", gen.value(r))
            if spot or r.random() < 0.1
            else whole
        )
    options: list[tuple[str, Callable[[], Any]]] = [
        (f"assign {whole!r} {shared}", lambda: doc.set((), whole, shared=shared)),
        (f"set {path} {value!r} {shared}", lambda: doc.set(path, value, shared=shared)),
        (f"set {path} {value!r} {shared} again", lambda: doc.set(path, value, shared=shared)),
        (
            f"set {path} + {key!r} {value!r} create {shared}",
            lambda: doc.set((*path, key, "z"), value, create=True, shared=shared),
        ),
        (f"delete {path} {where} {both}", lambda: doc.delete(path, comments=where, shared=both)),
        (f"insert {path} {value!r} {both}", lambda: doc.insert_at(path, r.randrange(3), value, shared=both)),
        (f"rename {path} {key!r}", lambda: doc.rename(path, key)),
        (f"comment {path} {where}", lambda: doc.set_comment(path, r.choice(["c", None, "# d"]), above=where)),
    ]
    return r.choice(options)


def check(seed: int) -> str:
    """Runs one case. Gives what happened, or raises AssertionError."""
    r = random.Random(seed)
    source = text(r)
    try:
        file = yamlkeep.loads(source)
    except (yamlkeep.YamlSyntaxError, yamlkeep.UnsupportedError, yamlkeep.LimitError):
        return "not YAML"
    assert file.text.encode() == source.encode(), f"rule 1: {source!r}"
    did = "read only"
    for _ in range(3):
        choice = edit(r, file)
        if choice is None:
            continue
        name, run = choice
        old = file.text
        try:
            run()
        except yamlkeep.EngineError as e:
            raise AssertionError(f"seed {seed}: {name}\n{old!r}\n{e}") from e
        except (yamlkeep.YamlKeepError, ValueError):
            assert file.text == old, f"a refused edit changed the text: {name}\n{old!r}"
            did = "refused"
            continue
        did = "edited"
        try:
            a = read(file)
        except yamlkeep.YamlKeepError:
            continue
        assert same(read(yamlkeep.loads(file.text)), a), f"seed {seed}: {name}\n{old!r}\n{file.text!r}"
    return did
