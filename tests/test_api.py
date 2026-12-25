"""The Python API."""

from __future__ import annotations

import copy
import datetime
import enum
import io
import math
import pickle
from pathlib import Path
from typing import Any

import pytest

import yamlkeep
from yamlkeep import (
    AmbiguousError,
    EditError,
    LimitError,
    Map,
    PathError,
    Seq,
    StaleError,
    UnsupportedError,
    YamlSyntaxError,
    loads,
)

DEPLOYMENT = """\
# Deploy
apiVersion: apps/v1
kind: Deployment
metadata:
  name:   web        # the name
spec:
  replicas: 3   # was 2
  containers:
    - name: web
      image: "nginx:1.25"   # pinned
      args: ["--port", '80']
"""


def test_one_line() -> None:
    f = loads(DEPLOYMENT)
    f["spec"]["replicas"] = 5
    assert f.text == DEPLOYMENT.replace("replicas: 3", "replicas: 5")
    assert f.changed
    assert f.diff(0) == "--- a/text\n+++ b/text\n@@ -7 +7 @@\n-  replicas: 3   # was 2\n+  replicas: 5   # was 2\n"


def test_reading() -> None:
    f = loads("a: 1\nb: [x, 2.5, true, null, {c: d}]\n80: http\nyes: no\n0x1F: 0o17\nf: .inf\n")
    assert f["a"] == 1
    assert isinstance(f["b"], Seq)
    assert list(f["b"])[:4] == ["x", 2.5, True, None]
    assert f["b"][-1]["c"] == "d"
    assert f["b"][1:3] == [2.5, True]
    assert f[80] == "http"
    assert f["yes"] == "no"
    assert f[31] == 15
    assert f["f"] == math.inf
    assert list(f) == ["a", "b", 80, "yes", 31, "f"]
    assert len(f) == 6
    assert "a" in f
    assert "z" not in f
    assert "80" not in f
    assert f.get("z", 9) == 9
    assert f.root.get("a") == 1
    assert dict(f.root.items())["a"] == 1
    assert list(f["b"][-1].values()) == ["d"]
    assert f["b"] == ["x", 2.5, True, None, {"c": "d"}]
    assert f["b"] != f.root
    assert repr(f["b"]) == "Seq(['x', 2.5, True, None, {'c': 'd'}])"
    with pytest.raises(KeyError, match="z"):
        f["z"]
    with pytest.raises(IndexError):
        f["b"][9]
    with pytest.raises(IndexError):
        f["b"][-9]


def test_paths() -> None:
    f = loads(DEPLOYMENT)
    assert f.at("spec.containers[0].image") == "nginx:1.25"
    assert f.at(("spec", "containers", -1, "name")) == "web"
    assert f.at("spec.nothing", None) is None
    with pytest.raises(PathError, match=r"'spec\.nothing' is not there"):
        f.at("spec.nothing.more")
    f.set("spec.containers[0].image", "nginx:1.26")
    f.set("spec.strategy.type", "Recreate", create=True)
    assert f.at("spec.strategy.type") == "Recreate"
    assert f.lines("spec.containers[0]") == (9, 11)
    g = loads('a:\n  "x.y/z": 1\n  k[0]: 2\n')
    assert g.at('a."x.y/z"') == 1
    assert g.at("a['k[0]']") == 2
    assert yamlkeep.parse_path("a.b[0][1].'c.d'[-1]") == ("a", "b", 0, 1, "c.d", -1)
    assert yamlkeep.parse_path(".") == yamlkeep.parse_path("") == ()
    assert yamlkeep.parse_path(".a") == ("a",)
    for bad in ("a.", "a..b", "a[", "a[x]", "a[0", "'a", "a'b'", "[0]b"):
        with pytest.raises(EditError):
            yamlkeep.parse_path(bad)


def test_a_map_is_a_mutable_mapping() -> None:
    f = loads("m:\n  a: 1\n  b: 2\n")
    m = f["m"]
    m["c"] = 3
    m.update({"a": 10, "d": 4})
    assert m.pop("b") == 2
    assert m.setdefault("a", 0) == 10
    assert m.setdefault("e", 5) == 5
    assert f.text == "m:\n  a: 10\n  c: 3\n  d: 4\n  e: 5\n"
    del m["c"]
    with pytest.raises(KeyError):
        del m["c"]
    m.clear()
    assert f.text == "m: {}\n"
    m["z"] = 1
    assert f.text == "m:\n  z: 1\n"


def test_a_seq_is_a_mutable_sequence() -> None:
    f = loads("s:\n- 1 # one\n- 2\n")
    s = f["s"]
    s.append(3)
    s.insert(0, 0)
    s.extend([4, 5])
    s += [6]
    assert s.pop() == 6
    assert s.pop(0) == 0
    s.remove(3)
    s[-1] = 50
    assert f.text == "s:\n- 1 # one\n- 2\n- 4\n- 50\n"
    assert s.index(4) == 2
    del s[1:3]
    assert f.text == "s:\n- 1 # one\n- 50\n"
    s[1:] = [7, 8]
    s.reverse()
    assert s == [8, 7, 1]
    with pytest.raises(IndexError):
        s[10] = 1
    with pytest.raises(IndexError):
        del s[10]
    with pytest.raises(IndexError):
        s[-10] = 1
    s.clear()
    assert f.text.startswith("s: []")


def test_views_follow_their_value() -> None:
    f = loads("s:\n- {n: a}\n- {n: b}\n- {n: c}\nm: {k: {x: 1}}\n")
    a, b, c = f["s"]
    del f["s"][0]
    assert b["n"] == "b"
    assert c["n"] == "c"
    f["s"].insert(0, {"n": "new"})
    c["n"] = "C"
    assert f["s"] == [{"n": "new"}, {"n": "b"}, {"n": "C"}]
    f.delete(("s", -1))
    with pytest.raises(StaleError):
        a["n"]
    with pytest.raises(StaleError):
        c["n"]
    k = f["m"]["k"]
    f.rename("m.k", "renamed")
    assert k["x"] == 1
    f["m"]["renamed"] = 5
    with pytest.raises(StaleError):
        k["x"]
    assert "StaleError" not in repr(k)
    assert "deleted or replaced" in repr(k)


def test_views_through_an_alias_do_not_point_at_the_wrong_item() -> None:
    f = loads("a: &x\n- {n: 1}\n- {n: 2}\nb: *x\n")
    far = f["b"][1]
    assert far["n"] == 2
    del f["a"][0]
    with pytest.raises(StaleError):
        far["n"]
    assert f["b"][0]["n"] == 2


def test_writing_types() -> None:
    f = loads("a: 1\n")
    for value, text in [
        ("x", "x"),
        ("1", '"1"'),
        (True, "true"),
        (None, "null"),
        (1.0, "1.0"),
        (1e16, "1.0e+16"),
        (1.5e-7, "1.5e-07"),
        (math.inf, ".inf"),
        (-math.inf, "-.inf"),
        (10**30, str(10**30)),
        ([], "[]"),
        ({}, "{}"),
        ("", '""'),
        ("é", "é"),
        ("\x1b", '"\\u001b"'),
        ("\u2028", '"\\u2028"'),
        ("\x7f\x85", '"\\u007f\\u0085"'),
    ]:
        f = loads("a: old\n")
        f["a"] = value
        assert f.text == f"a: {text}\n"
        assert f["a"] == value
        assert type(f["a"]) is type(value) or value in ([], {})
    f["a"] = math.nan
    assert f.text == "a: .nan\n"
    f["a"] = (1, 2)
    assert f["a"] == [1, 2]
    f["a"] = {1: {True: None}, "b": {None: 2.5}}
    assert f["a"].to_python() == {1: {True: None}, "b": {None: 2.5}}

    class Color(str, enum.Enum):
        RED = "red"

    class Level(enum.IntEnum):
        LOW = 1

    f["a"] = [Color.RED, Level.LOW]
    assert f["a"] == ["red", 1]

    class Indexed:
        def __index__(self) -> int:
            return 7

    f["a"] = Indexed()
    assert f["a"] == 7


def test_values_that_cannot_be_written() -> None:
    f = loads("a: 1\n")
    loop: list[Any] = []
    loop.append(loop)
    for value, error, text in [
        (datetime.date(2026, 1, 2), TypeError, "isoformat"),
        (b"x", TypeError, "decode"),
        (object(), TypeError, "object"),
        ({1, 2}, TypeError, "set"),
        ("\ud800", ValueError, "surrogate"),
        (loop, ValueError, "contains itself"),
        (10**5000, ValueError, "digits"),
    ]:
        with pytest.raises(error, match=text):
            f["a"] = value
    assert f.text == "a: 1\n"
    with pytest.raises(yamlkeep.YamlKeepError):
        f[(1, 2)] = 3
    assert f.text == "a: 1\n"
    f["a"] = {(1, 2): 3}
    assert f.to_python() == {"a": {(1, 2): 3}}


def test_copying_values_between_files() -> None:
    f, g = loads("a: {x: [1, 2]}\n"), loads("b: 1\n")
    g["b"] = f["a"]
    assert g.text == "b:\n  x:\n    - 1\n    - 2\n"
    assert f["a"] == g["b"]


def test_assigning_plain_data_back_edits_only_the_difference() -> None:
    f = loads("# top\na: 1 # one\nlist:\n  - x # first\n  # second\n  - y\nz: {k: 1}\n")
    data = f.to_python()
    data["list"].append("w")
    data["z"]["k"] = 2
    del data["a"]
    f.root = data
    assert f.text == "# top\nlist:\n  - x # first\n  # second\n  - y\n  - w\nz: {k: 2}\n"
    f.root = data
    assert f.to_python() == data


def test_comments() -> None:
    f = loads(DEPLOYMENT)
    assert f.comment("spec.replicas") == "was 2"
    assert f.comment("apiVersion", above=True) == "Deploy"
    assert f.comment("kind") is None
    assert f.set_comment("spec.replicas", "now 5")
    assert not f.set_comment("spec.replicas", "now 5")
    f.set_comment("kind", "# hash")
    f.set_comment("spec", "two\nlines", above=True)
    f.set_comment("metadata.name", None)
    assert "  replicas: 3   # now 5\n" in f.text
    assert "kind: Deployment # hash\n" in f.text
    assert "# two\n# lines\nspec:\n" in f.text
    assert "  name:   web\n" in f.text
    f.set_comment("spec.containers", "the list")
    assert "  containers: # the list\n" in f.text
    assert f.comment("spec", above=True) == "two\nlines"
    f.set_comment("spec", None, above=True)
    assert f.comment("spec", above=True) is None
    g = loads("a: {b: 1, c: 2}\n")
    with pytest.raises(UnsupportedError, match="would hide"):
        g.set_comment("a.b", "x")
    with pytest.raises(EditError):
        g.set_comment("a", "two\nlines")
    with pytest.raises(EditError):
        g.set_comment("a", "\x1b[31m")
    with pytest.raises(TypeError):
        g.set_comment("a", 5)  # type: ignore[arg-type]


def test_insert_key_and_rename() -> None:
    f = loads("a: 1\n# about b\nb: 2\n")
    f.insert_key((), "x", [1], before="b")
    f.insert_key((), "y", 2, after="b")
    assert f.text == 'a: 1\nx:\n  - 1\n# about b\nb: 2\n"y": 2\n'
    f.rename("b", "c")
    assert "c: 2" in f.text
    with pytest.raises(EditError, match="already there"):
        f.rename("c", "a")
    with pytest.raises(EditError, match="already there"):
        f.insert_key((), "a", 1, before="c")
    with pytest.raises(PathError):
        f.insert_key((), "q", 1, before="nothing")
    with pytest.raises(TypeError):
        f.insert_key((), "q", 1)
    with pytest.raises(EditError, match="has no key"):
        f.rename("x[0]", "q")


def test_documents() -> None:
    f = loads("a: 1\n---\nb: 2\n---\n- x\n")
    assert len(f.documents) == 3
    one, two, three = f.documents
    assert two["b"] == 2
    two["b"] = 3
    three.append((), "y")
    assert f.text == 'a: 1\n---\nb: 3\n---\n- x\n- "y"\n'
    assert one.to_python() == {"a": 1}
    with pytest.raises(AmbiguousError, match="3 documents"):
        f["a"]
    with pytest.raises(AmbiguousError):
        f.set("a", 1)


def test_empty_and_scalar_files() -> None:
    f = loads("")
    assert f.documents == ()
    f["a"] = {"b": 1}
    assert f.text == "a:\n  b: 1\n"
    g = loads("# nothing yet\n")
    g["a"] = 1
    assert g.text == "# nothing yet\na: 1\n"
    h = loads("---\n")
    assert h.root is None
    h["a"] = 1
    assert h.to_python() == {"a": 1}
    k = loads("5\n")
    k.root = 6
    assert k.text == "6\n"


def test_dumps_and_load(tmp_path: Path) -> None:
    assert yamlkeep.dumps({"a": [1, {"b": "no"}], "c": {}}) == 'a:\n  - 1\n  - b: "no"\nc: {}\n'
    assert yamlkeep.dumps("x") == "x\n"
    assert yamlkeep.dumps(None) == "null\n"
    f = loads("a: 1 # c\n")
    assert yamlkeep.dumps(f) == str(f) == "a: 1 # c\n"
    p = tmp_path / "x.yaml"
    p.write_bytes(b"a: 1\r\n")
    assert yamlkeep.load(p).to_bytes() == b"a: 1\r\n"
    assert yamlkeep.load(str(p))["a"] == 1
    with open(p, "rb") as fh:
        assert yamlkeep.load(fh)["a"] == 1
    assert yamlkeep.load(io.StringIO("a: 2"))["a"] == 2
    with pytest.raises(FileNotFoundError):
        yamlkeep.load(tmp_path / "nothing.yaml")


def test_errors_have_a_place() -> None:
    with pytest.raises(YamlSyntaxError) as e:
        loads("a: 1\nb: [1\n")
    assert (e.value.line, e.value.column) == (2, 4)
    assert str(e.value) == "line 2, column 4: this bracket is never closed"
    assert isinstance(e.value, ValueError)
    for bad in (b"\xff\xfe", b"a: \xff", b"a: \x00", "a: \x1b", b"\xfe\xffa"):
        with pytest.raises(YamlSyntaxError):
            loads(bad)


def test_shared_values() -> None:
    text = "base: &b\n  image: x # c\n  n: 1\nweb:\n  <<: *b\n  n: 2\nraw: *b\n"
    f = loads(text)
    assert f["web"].to_python() == {"image": "x", "n": 2}
    assert f["raw"] == {"image": "x", "n": 1}
    assert f["web"]["image"] == "x"
    with pytest.raises(AmbiguousError, match="here or everywhere"):
        f["web"]["image"] = "y"
    with pytest.raises(AmbiguousError):
        f["raw"]["image"] = "y"
    with pytest.raises(AmbiguousError):
        f["raw"] = 1
    with pytest.raises(AmbiguousError):
        del f["web"]["image"]
    with pytest.raises(AmbiguousError, match="still uses"):
        del f["base"]
    assert f.text == text
    f.set("web.image", "y", shared="here")
    assert f.text == text.replace("  n: 2\n", '  n: 2\n  image: "y"\n')
    f.set("raw.image", "z", shared="everywhere")
    assert "  image: z # c\n" in f.text
    f.set("raw", 5, shared="here")
    assert f.text.endswith("raw: 5\n")
    with pytest.raises(ValueError, match="here"):
        f.set("raw", 1, shared="nowhere")  # type: ignore[arg-type]
    del f["web"]["<<"]
    del f["base"]
    assert f.to_python() == {"web": {"n": 2, "image": "y"}, "raw": 5}


def test_duplicate_keys() -> None:
    text = "a: 1\nb: 2\na: 3\n"
    f = loads(text)
    assert f["b"] == 2
    f["b"] = 4
    for use in (lambda: f["a"], f.to_python, lambda: f.set("a", 1), lambda: f.delete("a"), lambda: list(f.root)):
        with pytest.raises(AmbiguousError, match="twice"):
            use()
    assert loads(text, duplicate_keys="last").to_python() == {"a": 3, "b": 2}
    first = loads(text, duplicate_keys="first")
    assert first["a"] == 1
    first["a"] = 9
    assert first.text == "a: 9\nb: 2\na: 3\n"


def test_tags() -> None:
    f = loads("a: !Ref x\nb: !!int '5'\nc: !!str 5\nd: !!python/object/apply:os.system ['echo hi']\n")
    assert f["a"] == "x"
    assert f["b"] == 5
    assert f["c"] == "5"
    assert f["d"] == ["echo hi"]
    assert f.tag("a") == "!Ref"
    assert f.tag("c") == "tag:yaml.org,2002:str"
    assert f.tag(()) is None
    f["a"] = "z"
    assert f.text.startswith("a: !Ref z\n")
    with pytest.raises(UnsupportedError, match="does not fit its tag"):
        loads("a: !!int x\n")["a"]


def test_limits() -> None:
    with pytest.raises(LimitError):
        loads("[" * 101)
    with pytest.raises(LimitError):
        loads("a: 1", max_bytes=3)
    with pytest.raises(LimitError):
        loads("[1, 2, 3]", max_nodes=3)
    with pytest.raises(LimitError):
        loads("[" * 100_000, max_depth=10**9)
    assert loads("[" * 200 + "]" * 200, max_depth=500).to_python()
    laughs = "a: &a [x, x, x, x, x, x, x, x, x]\n" + "".join(
        f"{c}: &{c} [{', '.join(['*' + p] * 9)}]\n" for p, c in zip("abcdefgh", "bcdefghi")
    )
    f = loads(laughs)
    assert f.text == laughs
    with pytest.raises(LimitError, match="aliases expand"):
        f.to_python()
    g = loads("a: &a [*a]\n")
    with pytest.raises(LimitError):
        g.to_python()
    with pytest.raises(LimitError):
        loads("a: &a {<<: *a}\n").to_python()
    with pytest.raises(LimitError):
        loads("a: " + "9" * 5000).to_python()
    with pytest.raises(ValueError):
        loads("a", max_depth=-1)


def test_copy_and_pickle() -> None:
    f = loads("a: 1\n")
    g = copy.copy(f)
    h = copy.deepcopy(f)
    g["a"] = 2
    assert (f["a"], g["a"], h["a"]) == (1, 2, 1)
    with pytest.raises(TypeError):
        pickle.dumps(f)
    with pytest.raises(TypeError):
        copy.copy(loads("a: [1]")["a"])
    with pytest.raises(TypeError):
        hash(f.root)


def test_mapping_as_key() -> None:
    f = loads("? [1, 2]\n: x\n? {a: 1}\n: y\n")
    with pytest.raises(UnsupportedError):
        f.to_python()
    assert loads("? [1, [2]]\n: x\n").to_python() == {(1, (2,)): "x"}


def test_source_keeps_digits() -> None:
    f = loads("a: 1.20\nb: 'x'\nc: 0x1F\nd: [1]\n")
    assert [f.source(k) for k in "abc"] == ["1.20", "x", "0x1F"]
    with pytest.raises(EditError):
        f.source("d")


def test_public_names() -> None:
    for name in yamlkeep.__all__:
        assert getattr(yamlkeep, name) is not None
    assert isinstance(loads("a: {}")["a"], Map)
