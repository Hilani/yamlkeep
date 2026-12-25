"""`Map` and `Seq` next to real dicts and lists: the same random statements must have the same result."""

from __future__ import annotations

import copy
import random
from typing import Any

import pytest

from yamlkeep import Map, Seq, StaleError, UnsupportedError, YamlFile, loads

TEXT = """\
a:
  - x: 1      # one
    y: [1, 2, 3]
  - x: two
  - [p, q]

  # last
  - 7
b: {c: {d: 1}, e: [], f: text}
c:
  k1: 0755
  k2: {n: null}
"""


def plain(value: Any) -> Any:
    return copy.deepcopy(value)


def collections(value: Any, path: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    if isinstance(value, dict):
        return [path, *(p for k, v in value.items() for p in collections(v, (*path, k)))]
    if isinstance(value, list):
        return [path, *(p for i, v in enumerate(value) for p in collections(v, (*path, i)))]
    return []


def inside(value: Any, path: tuple[Any, ...]) -> Any:
    for step in path:
        value = value[step]
    return value


def statement(r: random.Random, x: Any, y: Any, copied: Any) -> None:
    """One statement about a collection `x` and another value `y`. `copied` makes `y` independent."""
    if isinstance(x, (list, Seq)):
        n = len(x)
        i, j = (r.randrange(-n, n), r.randrange(-n, n)) if n else (0, 0)
        what = r.randrange(16)
        if what == 0 and n:
            x[i], x[j] = x[j], x[i]
        elif what == 1:
            x.reverse()
        elif what == 2:
            x.append(copied(y))
        elif what == 3:
            x.insert(i, copied(y))
        elif what == 4 and n:
            x.append(x.pop(i))
        elif what == 5 and n:
            del x[i]
        elif what == 6:
            a, b = sorted((r.randrange(n + 1), r.randrange(n + 1)))
            x[a:b] = [copied(y), 5]
        elif what == 7:
            del x[r.randrange(n + 1) :: 2]
        elif what == 8:
            x += [1, copied(y)]
        elif what == 9 and n:
            x[i] = copied(y)
        elif what == 10:
            x.extend([copied(v) for v in x[:2]])
        elif what == 11 and n:
            x[:] = [copied(v) for v in sorted(x, key=lambda v: repr(v.to_python() if isinstance(v, (Map, Seq)) else v))]
        elif what == 12 and n > 1:
            r.shuffle(x)
        elif what == 13:
            x.clear()
        elif what == 14 and n:
            old = x[i]
            x[i] = {"new": 1}
            x[i] = old
        return
    # A dict over a dict changes only what is different, so the order of keys can be another one.
    keys = sorted(x)
    k = r.choice(keys) if keys else "z"
    m = r.choice([*keys, "z", "w1"])
    what = r.randrange(9)
    if what == 0 and keys and m in x:
        x[k], x[m] = x[m], x[k]
    elif what == 1:
        x[m] = copied(y)
    elif what == 2 and keys:
        x["moved"] = x.pop(k)
    elif what == 3 and keys:
        del x[k]
    elif what == 4:
        x.update({"u1": copied(y), "u2": 2})
    elif what == 5:
        x.setdefault(m, [])
    elif what == 6 and keys:
        x.update({keys[-1]: copied(x[keys[0]])})
    elif what == 7 and keys:
        old = x[k]
        x[k] = {"new": 1}
        x[k] = old
    elif what == 8:
        x |= {"v1": copied(y)}


def test_the_same_as_dicts_and_lists(seeds: int) -> None:
    for seed in range(seeds):
        file = loads(TEXT)
        data = file.to_python()
        for step in range(5):
            r = random.Random(seed * 100 + step)
            x, y = r.choice(collections(data)), r.choice(collections(data))
            state = r.getstate()
            want = plain(data)
            # A view goes to another place as it is; a real dict would be in two places at once.
            statement(r, inside(want, x), inside(want, y), plain)
            r.setstate(state)
            statement(r, file.at(x), file.at(y), lambda v: v)
            assert file.to_python() == want, f"seed {seed} step {step}: {x} {y}\n{data}"
            assert loads(file.text).to_python() == want
            data = want


def test_a_replaced_value_can_go_back() -> None:
    f = loads("image:\n  repo: shop\n  mode: 0644\nother: 1\n")
    old = f["image"]
    f["image"] = {"repo": "tmp"}
    with pytest.raises(StaleError):
        old["repo"]
    f["image"] = old
    assert f.text == "image:\n  repo: shop\n  mode: 0644\nother: 1\n"
    inner = loads("a: {b: {c: 1}}\n")
    b = inner["a"]["b"]
    inner["a"] = 1
    inner["d"] = b
    assert inner.text == "a: 1\nd:\n  c: 1\n"


def test_a_copy_keeps_the_way_values_are_written() -> None:
    f = loads("- name: one   # c\n  become: yes\n  mode: 0644\n  version: 3.10\n  day: 2001-12-14\n  no: 'x'\n")
    f.root.append(f[0])
    assert f.text.split("- ", 2)[
        2
    ] == "name: one\n  become: yes\n  mode: 0644\n  version: 3.10\n  day: 2001-12-14\n  \"no\": 'x'\n".replace(
        '"no"', "no"
    ).replace("'x'", "x")


def test_a_copy_never_loses_a_tag() -> None:
    f = loads("r:\n  E: !Ref A\nl: [!Ref A, !Ref B]\n")
    for do in (lambda: f.set("r2", f["r"]), f["l"].reverse, lambda: f["l"].__setitem__(slice(0, 0), [1])):
        before = f.text
        with pytest.raises(UnsupportedError, match="'!Ref' would be lost"):
            do()
        assert f.text == before
    f["r2"] = f["r"].to_python()
    assert f["r2"] == {"E": "A"}


def test_views_do_not_pile_up() -> None:
    f = loads("a: {b: 1}\n")
    for i in range(1000):
        f["a"]["b"] = i
    assert len(f._log) < 5


def test_documents_have_the_views_of_a_dict() -> None:
    f = loads("a: 1\nb: {c: 2}\n")
    assert list(f.keys()) == ["a", "b"]
    assert dict(f.items())["b"] == {"c": 2}
    assert next(iter(f.values())) == 1
    assert isinstance(f["b"], Map)
    assert list(loads("").keys()) == []
    with pytest.raises(ValueError, match="not a mapping"):
        YamlFile("[1]").keys()


def test_a_view_that_cannot_be_followed_has_no_old_value() -> None:
    f = loads("a: &x [{n: 1}, {n: 2}, {n: 3}]\nb: *x\n")
    last = f["b"][2]
    f["a"].pop(0)  # through the alias, the item has another index now
    with pytest.raises(StaleError):
        f["c"] = last
    assert f.text == "a: &x [{n: 2}, {n: 3}]\nb: *x\n"


def test_a_deleted_value_can_go_to_another_place() -> None:
    f = loads("a:\n  mode: 0644\nb: [{x: 1}, {x: 2}]\n")
    a, x = f["a"], f["b"][1]
    del f["a"], f["b"][1]
    f["c"] = a
    f["b"].insert(0, x)
    assert f.text == "b: [{x: 2}, {x: 1}]\nc:\n  mode: 0644\n"
