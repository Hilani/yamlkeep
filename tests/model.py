"""The four rules, checked against plain Python data and against other parsers."""

from __future__ import annotations

import copy
import random
import re
from typing import Any

from ruamel.yaml import YAML

import gen
import yamlkeep


def same(a: Any, b: Any) -> bool:
    """Equal in value and type. In Python 1 == True == 1.0, and nan != nan."""
    if type(a) is not type(b):
        return False
    if isinstance(a, float):
        return a == b or (a != a and b != b)
    if isinstance(a, dict):
        return (
            len(a) == len(b)
            and all(same(x, y) for x, y in zip(sorted(a, key=repr), sorted(b, key=repr)))
            and all(same(v, b[k]) for k, v in a.items())
        )
    if isinstance(a, list):
        return len(a) == len(b) and all(map(same, a, b))
    return bool(a == b)


def read(file: yamlkeep.YamlFile) -> list[Any]:
    return [d.to_python() for d in file.documents]


def ruamel(text: str) -> Any:
    """What ruamel.yaml reads, or an exception."""
    y = YAML(typ="safe", pure=True)
    y.constructor.yaml_constructors = dict(y.constructor.yaml_constructors)
    try:
        return list(y.load_all(text))
    except Exception as e:
        return e


def apply(data: Any, path: tuple[Any, ...], op: str, arg: Any) -> Any:
    """The same edit on plain data. Gives the new data, or None when plain data cannot do it."""
    data = copy.deepcopy(data)
    if not path:
        return arg if op == "set" else data
    *way, last = path
    at = data
    for step in way:
        at = at[step]
    if op == "set":
        at[last] = arg
    elif op == "delete":
        del at[last]
    elif op == "insert":
        at[last].insert(*arg)
    elif op == "rename":
        items = [(arg if same(k, last) else k, v) for k, v in at.items()]
        at.clear()
        at.update(items)
    elif op == "comment":
        pass
    return data


def at(data: Any, path: tuple[Any, ...]) -> Any:
    for step in path:
        data = data[step]
    return data


def text_lines(text: str) -> list[str]:
    return re.split(r"\r\n|\n|\r", text)


def comments_of(text: str) -> list[str]:
    return [m for line in text_lines(text) for m in re.findall(r"(?:^|\s)(#.*)$", line)]


def untouched(old: str, new: str, first: int, last: int, deleted: bool = False) -> bool:
    """Whether all lines outside `first..last` are the same, with these exceptions, which belong to an
    edit: comments directly around the value, one comma, a key that moves up to its dash, and empty lines
    around a deleted value."""
    a, b = text_lines(old.lstrip("\ufeff")), text_lines(new.lstrip("\ufeff"))
    top = first - 1
    while top > 0 and re.match(r"\s*(#|$)" if deleted else r"\s*#", a[top - 1]):
        top -= 1
    rest = last
    while rest < len(a) - 1 and re.match(r"\s*(#|$)", a[rest]):
        rest += 1
    if re.match(r"\s*-\s", a[first - 1]) and rest < len(a) - 1 and any(a[rest].strip() in x for x in b[top:first]):
        rest += 1
    above, below = a[:top], a[rest:]
    commas = [i for i, (x, y) in enumerate(zip(above, b)) if x != y]
    if len(commas) > 1 or (
        commas
        and above[commas[0]].replace(",", "", 1) != b[commas[0]].replace(",", "", 1)
        and above[commas[0]].replace(",", "") != b[commas[0]].replace(",", "")
    ):
        return False
    return len(b) >= len(above) and (len(below) <= 1 or b[-len(below) :] == below)


def check(seed: int, edits: int = 4) -> dict[str, int]:
    """Makes a file and edits it. Raises AssertionError when a rule is broken."""
    g = gen.Gen(seed)
    r = random.Random(seed * 7919 + 1)
    text = g.file()
    seen = {"files": 1, "edits": 0, "refused": 0, "no change": 0, "checked by ruamel.yaml": 0}
    try:
        file = yamlkeep.loads(text)
    except yamlkeep.YamlSyntaxError as e:
        # The one mistake that the generator makes, in one of 200,000 files.
        assert "an empty line at the start of a block scalar" in str(e)
        return seen
    assert file.text == text, "rule 1"
    before = read(file)
    oracle = same(ruamel(text), before)
    for _ in range(edits):
        n = r.randrange(len(before)) if before else 0
        if not before:
            break
        doc = file.documents[n]
        data = before[n]
        path = r.choice(gen.paths(data))
        op = r.choice(["set", "set", "set", "delete", "insert", "add", "rename", "comment", "assign"])
        arg: Any = None
        old = file.text
        first, last = doc.lines(path)
        want: Any
        try:
            if op == "set":
                arg = gen.value(r)
                want = apply(data, path, op, arg)
                doc.set(path, arg)
            elif op == "delete":
                if not path:
                    continue
                want = apply(data, path, op, None)
                if len(doc.at(path[:-1])) == 1:  # the collection becomes `{}` or `[]`
                    first, last = doc.lines(path[:-1])
                doc.delete(path, comments=r.random() < 0.3)
            elif op == "insert":
                lists = [p for p in gen.paths(data) if isinstance(doc.at(p), yamlkeep.Seq)]
                if not lists:
                    continue
                path = r.choice(lists)
                size = len(doc.at(path))
                arg = (r.choice([0, size, r.randrange(size + 1)]), gen.value(r))
                want = apply({0: data}, (0, *path), op, arg)[0]
                first, last = doc.lines(path)
                doc.insert_at(path, *arg)
            elif op == "add":
                maps = [p for p in gen.paths(data) if isinstance(doc.at(p), yamlkeep.Map)]
                if not maps:
                    continue
                path = r.choice(maps)
                key = r.choice(gen.KEYS)
                if key in doc.at(path):
                    continue
                arg = (key, gen.value(r))
                want = apply({0: data}, (0, *path, key), "set", arg[1])[0]
                first, last = doc.lines(path)
                doc.set((*path, key), arg[1])
            elif op == "rename":
                if not path or isinstance(path[-1], int):
                    continue
                arg = r.choice(gen.KEYS)
                if arg in apply({0: data}, (0, *path[:-1]), "", None)[0] if len(path) == 1 else False:
                    continue
                want = apply(data, path, op, arg)
                doc.rename(path, arg)
            elif op == "assign":
                # Change plain data in several places and assign all of it back.
                want = copy.deepcopy(data)
                for _ in range(r.randrange(1, 5)):
                    spot = r.choice(gen.paths(want))
                    how = r.choice(["set", "delete"] if spot else ["set"])
                    if spot or r.random() < 0.05:
                        want = apply(want, spot, how, gen.value(r))
                path = ()
                first, last = doc.lines(())
                doc.root = want
            else:
                arg = r.choice(["note", "# x: y", "'", "", None])
                want = data
                doc.set_comment(path, arg, above=r.random() < 0.5)
        except (yamlkeep.AmbiguousError, yamlkeep.UnsupportedError, yamlkeep.EditError):
            assert file.text == old, "a refused edit changed the text"
            seen["refused"] += 1
            continue
        new = file.text
        where = f"seed {seed}: {op} {path!r} {arg!r}\n--- before\n{old!r}\n--- after\n{new!r}\n"
        seen["edits"] += 1
        after = read(file)
        # A comment next to a single value survives when the value changes.
        if op == "set" and path and not isinstance(at(data, path), (dict, list)):
            for mark in ("# c", "# x: y", "# ]", "# '\""):
                if mark not in repr(at(data, path)):
                    assert new.count(mark) >= old.count(mark), f"a comment is gone\n{where}"
        # Rule 3, for the edited document. A shared value may change in more places, and then the
        # engine has refused or the anchor itself was edited.
        shared = "&" in old and "*" in old
        if not shared:
            assert same(after[n], want), f"rule 3\n{where}--- want\n{want!r}\n--- got\n{after[n]!r}"
        for i, (x, y) in enumerate(zip(before, after)):
            assert i == n or same(x, y), f"rule 3, other document\n{where}"
        # Rule 2: lines above and below the edited value are the same.
        assert untouched(old, new, first, last, op in ("delete", "assign")), f"rule 2 (lines {first} to {last})\n{where}"
        # A new parse of the text gives the same data, and so does another parser.
        assert same(read(yamlkeep.loads(new)), after), f"new parse\n{where}"
        if oracle and not shared and not any(c in repr(arg) for c in ("1_000", "2001-12", "12:30", "\\t")):
            theirs = ruamel(new)
            assert not isinstance(theirs, Exception), f"ruamel.yaml cannot read it: {theirs}\n{where}"
            assert same(theirs, after), f"ruamel.yaml reads other data\n{where}--- ruamel\n{theirs!r}\n--- yamlkeep\n{after!r}"
            seen["checked by ruamel.yaml"] += 1
        if new == old:
            seen["no change"] += 1
        before = after
    return seen
