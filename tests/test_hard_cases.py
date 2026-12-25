"""Bugs that a hostile review found, and that random tests had not seen."""

from __future__ import annotations

import enum
import io
import os
import random
import threading
import time
from pathlib import Path
from typing import Any

import pytest
import yaml

import yamlkeep
from yamlkeep import AmbiguousError, EditError, FileChangedError, LimitError, PathError, StaleError, UnsupportedError, loads
from yamlkeep._save import diff

# ---- Values that point into a file -------------------------------------------------------------------


def test_deleting_a_number_key_moves_nothing() -> None:
    f = loads("r:\n  200: {d: ok}\n  201: {d: created}\n  202: {d: accepted}\n")
    v = f["r"][202]
    del f["r"][200]
    v["d"] = "X1"
    assert f["r"].to_python() == {201: {"d": "created"}, 202: {"d": "X1"}}
    for key, _ in f["r"].items():
        del f["r"][key]
    assert f["r"] == {}


def test_indexes_from_the_end() -> None:
    f = loads("items:\n- {n: a}\n")
    last = f.at("items[-1]")
    f["items"].append({"n": "b"})
    last["n"] = "X1"
    assert f["items"] == [{"n": "X1"}, {"n": "b"}]
    g = loads("rows:\n- cells:\n  - {n: 0}\n  - {n: 1}\n  - {n: 2}\n")
    v = g["rows"][0]["cells"][1]
    g.delete("rows[-1].cells[0]")
    v["n"] = 11
    g.insert_at("rows[-1].cells", 0, 5)
    v["n"] += 1
    assert g.at("rows[0].cells").to_python() == [5, {"n": 12}, {"n": 2}]
    with pytest.raises(PathError, match="no item -9 in a list of 3"):
        g.at("rows[0].cells[-9]")


def test_edits_through_an_alias_or_an_enum() -> None:
    f = loads("a: &x\n- {n: 1}\n- {n: 2}\nb: *x\n")
    v = f["a"][1]
    f.insert_at("b", 0, {"n": 0}, shared="everywhere")
    with pytest.raises(StaleError):
        v["n"]

    class Key(str, enum.Enum):
        ITEMS = "items"

    g = loads("items:\n- {n: 1}\n- {n: 2}\n")
    w = g["items"][1]
    del g[Key.ITEMS][0]
    w["n"] = 22
    assert g["items"] == [{"n": 22}]


def test_a_view_in_another_thread() -> None:
    """Inserting in front of an item in one thread never makes another thread see its neighbour."""
    f = loads("s:\n- {id: x}\n- {id: me}\n- {id: y}\n")
    me = f["s"][1]
    wrong: list[Any] = []
    stop = threading.Event()

    def look() -> None:
        while not stop.is_set():
            try:
                if me["id"] != "me":
                    wrong.append(1)
            except Exception as e:
                wrong.append(e)

    thread = threading.Thread(target=look)
    thread.start()
    for _ in range(1500):
        f.insert_at("s", 0, 1)
        f.delete("s[0]")
    stop.set()
    thread.join()
    assert not wrong


def test_values_that_leave_the_file_are_plain_data() -> None:
    f = loads("s:\n- {n: a}\n- 2\nm: {x: {y: 1}, z: [1]}\n")
    assert f["s"].pop() == 2
    first = f["s"].pop(0)
    assert first == {"n": "a"}
    assert type(first) is dict
    assert f["m"].popitem() == ("z", [1])
    assert f["m"].pop("x") == {"y": 1}
    assert f["m"].pop("x", 5) == 5
    assert f["m"].pop("x", default=None) is None
    with pytest.raises(KeyError):
        f["m"].pop("x")
    with pytest.raises(KeyError):
        f["m"].popitem()
    with pytest.raises(IndexError):
        f["s"].pop()


def test_setdefault_gives_the_value_in_the_file() -> None:
    f = loads("a: {}\n")
    f["a"].setdefault("env", []).append("X=1")
    f["a"].setdefault("env", []).append("Z=1")
    f["a"] |= {"b": 1}
    assert f.to_python() == {"a": {"env": ["X=1", "Z=1"], "b": 1}}


def test_several_edits_are_all_or_nothing() -> None:
    f = loads("s:\n- &x a\n- b\n- c\nt: *x\nm: {}\n")
    before = f.text
    with pytest.raises(AmbiguousError):
        del f["s"][0:3]
    assert f.text == before
    with pytest.raises(TypeError):
        f["s"].extend([1, 2, object()])
    assert f.text == before
    with pytest.raises(TypeError):
        f["m"].update({"a": 1, "b": object()})
    assert f.text == before
    del f["s"][1:3]
    assert f["s"] == ["a"]


def test_empty_documents() -> None:
    for text in ("", "# nothing\n", "---\n", "~\n"):
        f = loads(text)
        assert f
        assert f.root is None
        assert f.to_python() is None
        assert f.get("a", "d") == "d"
        assert "a" not in f
        assert len(f) == 0
        assert list(f) == []
        with pytest.raises(KeyError):
            f["a"]
    assert loads("5\n")
    assert loads("a\n---\nb\n")


def test_lists_as_keys() -> None:
    f = loads("? [1, 2]\n: x1\n? [3]\n: {a: 1}\nb: 2\n")
    assert f.root[(1, 2)] == "x1"
    assert f.root[(3,)] == {"a": 1}
    assert (1, 2) in f.root
    assert (9,) not in f.root
    assert f.root.get((9,), 0) == 0
    assert dict(f.root.items()) == {(1, 2): "x1", (3,): {"a": 1}, "b": 2}


# ---- What other readers see ---------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["http://c/z?q=1", "really?", "a?b", "a:?", "?x", ":x", "a:b", "x,", "-", "--port=80", "a]"])
def test_strings_inside_brackets(text: str) -> None:
    f = loads("a: [x1]\nb: {k1: x1}\n")
    f["a"].append(text)
    f["b"][text] = text
    f["b"]["k2"] = [text]
    want = {"a": ["x1", text], "b": {"k1": "x1", text: text, "k2": [text]}}
    for loader in (yaml.SafeLoader, getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
        assert yaml.load(f.text, Loader=loader) == want


def test_a_yaml_1_1_boolean_stays_one() -> None:
    f = loads("become: yes\nother: 'yes'\nname: x1\n")
    f["become"] = "no"
    f["other"] = "no"
    f["name"] = "no"
    assert f.text == "become: no\nother: 'no'\nname: 'no'\n"


# ---- Assigning data back --------------------------------------------------------------------------------


def test_comments_stay_with_their_items() -> None:
    f = loads("images:\n  - nginx:1.2   # pinned\n  - redis:6     # do not upgrade\n  - app:3\n")
    f["images"] = [*f["images"].to_python()[1:], "new:1"]
    assert f.text == "images:\n  - redis:6     # do not upgrade\n  - app:3\n  - new:1\n"
    f["images"] = ["first:1", "redis:6", "app:4", "new:1"]
    assert f.text == "images:\n  - first:1\n  - redis:6     # do not upgrade\n  - app:4\n  - new:1\n"


def test_clearing_keeps_comments() -> None:
    text = "resources:\n  # We usually recommend\n  # limits:\n  #   cpu: 100m\n  requests:\n    cpu: 1 # one\nb: 1\n"
    f = loads(text)
    f["resources"].clear()
    assert f.text == "resources: {}\n  # We usually recommend\n  # limits:\n  #   cpu: 100m\nb: 1\n"
    g = loads(text)
    g.set("resources", {})
    assert g.text == f.text


def test_files_with_merge_keys_can_be_assigned_back() -> None:
    text = "base: &b\n  restart: always\nweb:\n  <<: *b\n  image: a1 # a\ndb:\n  <<: *b\n  image: b1 # b\n"
    f = loads(text)
    data = f.to_python()
    f.root = data
    assert f.text == text
    data["db"]["image"] = "b2"
    data["db"]["ports"] = [1]
    f.root = data
    assert f.text == text.replace("image: b1 # b\n", "image: b2 # b\n  ports:\n    - 1\n")
    f["web"]["restart"] = "always"  # already so
    data["web"]["restart"] = "never"
    with pytest.raises(AmbiguousError, match="'restart', which comes from '<<'"):
        f.root = data
    del data["web"]["restart"]
    before = f.text
    with pytest.raises(AmbiguousError):
        f.root = data
    assert f.text == before


def test_shared_places_cannot_become_different() -> None:
    f = loads("a: &x [1]\nb: *x\n")
    with pytest.raises(AmbiguousError, match="share one anchor"):
        f.set((), {"a": [2], "b": [3]}, shared="everywhere")
    assert f.text == "a: &x [1]\nb: *x\n"
    f.set((), {"a": [2], "b": [2]}, shared="everywhere")
    assert f.text == "a: &x [2]\nb: *x\n"
    f.set((), {"a": [2], "b": [3]}, shared="here")
    assert f.text == "a: &x [2]\nb:\n  - 3\n"


def test_deleting_a_key_that_hides_a_merged_one() -> None:
    f = loads("base: &b {x: 1}\nweb:\n  <<: *b\n  x: 2\n  z1: 3\n")
    with pytest.raises(AmbiguousError, match="would come from '<<'"):
        del f["web"]["x"]
    with pytest.raises(AmbiguousError):
        f.rename("web.x", "w1")
    del f["web"]["z1"]
    f.delete("web.x", shared="here")
    assert f["web"].to_python() == {"x": 1}


def test_a_merged_mapping_must_stay_a_mapping() -> None:
    f = loads("x: &c {a: 1}\ns:\n  <<: *c\nt:\n  <<: [*c]\n")
    for value in (None, 5, [1]):
        with pytest.raises(AmbiguousError, match="must stay a mapping"):
            f["x"] = value
    f["x"] = {"b": 2}
    assert f["s"].to_python() == f["t"].to_python() == {"b": 2}
    with pytest.raises(UnsupportedError):
        f.set(("s", "<<"), 5, shared="here")


def test_two_merge_keys() -> None:
    text = "c:\n  <<: {x: 1}\n  <<: {x: 2}\n"
    with pytest.raises(AmbiguousError, match="twice"):
        loads(text).to_python()
    assert loads(text, duplicate_keys="last").to_python() == yaml.safe_load(text) == {"c": {"x": 2}}
    assert loads(text, duplicate_keys="first").at("c.x") == 1


def test_keys_that_python_takes_for_the_same() -> None:
    f = loads("1: a\ntrue: b\nz: 1\n")
    assert f[1] == "a"
    assert f[True] == "b"
    with pytest.raises(UnsupportedError, match="equal to another key"):
        f.to_python()


def test_long_keys() -> None:
    f = loads("a: 1\n")
    for value in ({"k" * 1100: 1}, [{"\x01" * 300: 1}]):
        with pytest.raises(UnsupportedError, match="longer than 1000"):
            f["a"] = value
    with pytest.raises(UnsupportedError, match="longer than 1000"):
        f.set(("\x01" * 300,), 1)
    f["k" * 900] = 1
    assert f["k" * 900] == 1


def test_a_list_is_not_made_from_an_index() -> None:
    f = loads("a: 1\n")
    with pytest.raises(PathError, match="a list cannot be made"):
        f.set("q[0]", "x", create=True)


# ---- Files -----------------------------------------------------------------------------------------------


def test_saving_to_the_own_path_looks_for_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "a.yaml"
    p.write_text("a: 1\n")
    f = yamlkeep.load(p)
    f["a"] = 2
    p.write_text("a: 1\nb: 1\n")
    with pytest.raises(FileChangedError):
        f.save(p)
    assert p.read_text() == "a: 1\nb: 1\n"
    # The working directory may change between loading and saving.
    monkeypatch.chdir(tmp_path)
    g = yamlkeep.load("a.yaml")
    g["a"] = 3
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "a.yaml").write_text("a: 1\nb: 1\n")
    monkeypatch.chdir(tmp_path / "other")
    g.save()
    assert p.read_text() == "a: 3\nb: 1\n"
    assert Path("a.yaml").read_text() == "a: 1\nb: 1\n"


@pytest.mark.skipif(os.name != "posix", reason="needs POSIX")
def test_new_files_get_usual_rights(tmp_path: Path) -> None:
    old = os.umask(0o027)
    try:
        yamlkeep.loads("a: 1\n").save(tmp_path / "x.yaml")
    finally:
        os.umask(old)
    assert (tmp_path / "x.yaml").stat().st_mode & 0o777 == 0o640
    name = "名" * 82 + ".yaml"
    yamlkeep.loads("a: 1\n").save(tmp_path / name)
    assert (tmp_path / name).exists()


def test_text_mode_files_do_not_lose_line_breaks(tmp_path: Path) -> None:
    p = tmp_path / "a.yaml"
    p.write_bytes(b"a: 1\r\n")
    with open(p, encoding="utf-8") as fh, pytest.raises(EditError, match="text mode"):
        yamlkeep.load(fh)
    with open(p, encoding="utf-8", newline="") as fh:
        assert yamlkeep.load(fh).text == "a: 1\r\n"
    assert yamlkeep.load(io.StringIO("a: 1\n")).text == "a: 1\n"


# ---- Time and memory ---------------------------------------------------------------------------------------


def timed(run: Any) -> float:
    start = time.perf_counter()
    run()
    return time.perf_counter() - start


def test_hostile_aliases_and_tags() -> None:
    long = "a: &a " + "x" * 50_000 + "\nb: [" + ", ".join(["*a"] * 10_000) + "]\n"
    f = loads(long)
    with pytest.raises(LimitError):
        f.to_python()
    with pytest.raises(LimitError):
        list(f["b"])
    with pytest.raises(LimitError):
        loads("%TAG !a! " + "x" * 100_000 + "\n---\n" + "".join(f"- !a!{i} v\n" for i in range(1000)))
    keys = ", ".join(f"k{i}: 1" for i in range(1000))
    merges = f"a: &a {{{keys}}}\nb: &b {{<<: [{', '.join(['*a'] * 1000)}]}}\nc: {{<<: [{', '.join(['*b'] * 80)}]}}\n"
    g = loads(merges)
    start = time.perf_counter()
    with pytest.raises(LimitError):
        g["c"].to_python()
    with pytest.raises(LimitError):
        g["c"]["nothing"]
    assert time.perf_counter() - start < 3


def test_large_files_take_no_square_time() -> None:
    f = loads("".join(f"key{i}: {i}\n" for i in range(30_000)))
    data = f.to_python()
    data["key777"] = "x"
    data["new"] = 1
    del data["key5"]
    assert timed(lambda: setattr(f, "root", data)) < 3
    assert f.to_python() == data
    lines = "- a: 1\n" + "".join(f"- {i % 101}\n" for i in range(80_000))
    g = loads(lines)
    g[0]["a"] = 2
    g[40_000] = "x"
    assert timed(g.diff) < 3
    assert g.diff(0).count("\n+") == 3


def test_diffs_are_right() -> None:
    """A diff that is applied to the old text gives the new one."""
    r = random.Random(3)
    for _ in range(400):
        a = [r.choice("abcdefg") for _ in range(r.randrange(60))]
        b = list(a)
        for _ in range(r.randrange(5)):
            at = r.randrange(len(b) + 1)
            b[at : at + r.randrange(4)] = [r.choice("abcxyz") for _ in range(r.randrange(4))]
        old, new = "".join(x + "\n" for x in a), "".join(x + "\n" for x in b)
        out: list[str] = []
        place = 0
        for line in diff(old.encode(), new.encode(), "x", r.choice([0, 1, 3])).splitlines()[2:]:
            if line.startswith("@@"):
                first, _, size = line.split()[1][1:].partition(",")
                start = int(first) - (size != "0")
                out += a[place:start]
                place = start
            elif line[0] == "-":
                assert a[place] == line[1:]
                place += 1
            elif line[0] == " ":
                assert a[place] == line[1:]
                out.append(line[1:])
                place += 1
            else:
                out.append(line[1:])
        out += a[place:]
        assert out == b


def test_deep_values_in_a_small_stack() -> None:
    """The deepest value allowed by default fits in the 512 KB of a thread on macOS."""

    def nest(depth: int, leaf: Any) -> Any:
        for i in range(depth):
            leaf = {"a": leaf, "b": i} if i % 2 else [leaf, i]
        return leaf

    done = []

    def work() -> None:
        f = loads("")
        f.root = nest(98, 1)
        f.root = nest(98, 2)
        f.root = nest(98, [3])
        done.append(f.to_python() == nest(98, [3]))

    old = threading.stack_size(512 * 1024)
    try:
        thread = threading.Thread(target=work)
        thread.start()
        thread.join()
    finally:
        threading.stack_size(old)
    assert done == [True]


# ---- Findings of the second review ---------------------------------------------------------------


def edited(text: str, method: str, *args: Any, **options: Any) -> str:
    f = loads(text)
    getattr(f, method)(*args, **options)
    return f.text


STEPS = """\
steps:
  - name: a
    run: a

  # second
  - name: b
    run: b

  - name: c
    run: c
"""


def test_empty_lines_between_entries() -> None:
    new = "  - name: x\n\n"
    a, b, c = "  - name: a\n    run: a\n\n", "  # second\n  - name: b\n    run: b\n\n", "  - name: c\n    run: c\n"
    head = "steps:\n"
    assert edited(STEPS, "insert_at", "steps", 0, {"name": "x"}) == head + new + a + b + c
    assert edited(STEPS, "insert_at", "steps", 1, {"name": "x"}) == head + a + new + b + c
    assert edited(STEPS, "append", "steps", {"name": "x"}) == STEPS + "\n  - name: x\n"
    assert edited(STEPS, "delete", "steps[0]") == head + b + c
    assert edited(STEPS, "delete", "steps[1]", comments=True) == head + a + c
    assert edited(STEPS, "delete", "steps[1]") == head + a + "  # second\n\n" + c
    assert edited(STEPS, "delete", "steps[2]") == (head + a + b)[:-1]
    # Empty lines that are part of a text stay.
    assert edited("a: |+\n  x\n\nb: 1\n\nc: 2\n", "delete", "b") == "a: |+\n  x\n\nc: 2\n"
    assert edited("a: |+\n  x\n\nb: 1\n", "delete", "b") == "a: |+\n  x\n\n"


def test_a_new_key_stays_with_its_neighbour() -> None:
    text = "db_port: 1\ndb_x: 2\n\n# Cache\nredis: x\n"
    want = "db_port: 1\ndb_x: 2\ndb_name: shop\n\n# Cache\nredis: x\n"
    assert edited(text, "insert_key", (), "db_name", "shop", after="db_x") == want
    # Comments at the top are about the file.
    text = "# Copyright\n# SPDX: MIT\nname: x\n"
    assert edited(text, "insert_key", (), "v", 1, before="name") == "# Copyright\n# SPDX: MIT\nv: 1\nname: x\n"


@pytest.mark.parametrize(
    ("text", "value", "want"),
    [
        (
            "a: >\n  select *\n  from x\n  where y\nb: 1\n",
            "select * from x where z\n",
            "a: >\n  select *\n  from x\n  where z\nb: 1\n",
        ),
        ("a: >-\n  select *\n\n  from x\n  where y", "select *\nfrom xy where y", "a: >-\n  select *\n\n  from xy\n  where y"),
        ("a: one two\n  three four\n\n  five # c\n", "one two threee four\nfive", "a: one two\n  threee four\n\n  five # c\n"),
        ('a: "one é two\n  three four"\n', 'one é two three "four"', 'a: "one é two\n  three \\"four\\""\n'),
        ("a: 'it''s\n  a'\n", "it's b", "a: 'it''s\n  b'\n"),
        ("a: 'it''s\n  a'\n", "it's a's", "a: 'it''s\n  a''s'\n"),
        # Only the last line break is different, and that is in the header.
        ("a: >3\n   b c\nd: 1\n", "b c", "a: >3-\n   b c\nd: 1\n"),
        ("a: >-\n  b\n  c\nd: 1\n", "b c\n", "a: >\n  b c\nd: 1\n"),
        # What is left would be a number or a boolean for some readers.
        ("a: 1e3\n  more words\n", "1_000", 'a: "1_000"\n'),
        ("a: no\n  more\n", "no", 'a: "no"\n'),
        ("a: [no\n  more, 2001-12-14\n  x]\n", ["no", "2001-12-14"], 'a: ["no", "2001-12-14"]\n'),
        # Not worth it, and written anew.
        ('a: "one\\ttwo\n  three"\n', "one\ttwo four", 'a: "one\\ttwo four"\n'),
        ("a: one\n  two\n", "one: two", 'a: "one: two"\n'),
    ],
)
def test_one_word_in_a_long_text(text: str, value: str, want: str) -> None:
    assert edited(text, "set", "a", value) == want


def test_quotes_that_are_needed_do_not_spread() -> None:
    text = "responses:\n  '200':\n    description: OK\n"
    new = "  '500':\n    description: Oops\n    content:\n      a: 1\n"
    assert edited(text, "set", ("responses", "500"), {"description": "Oops", "content": {"a": 1}}) == text + new
    text = 'data:\n  mode: "1"\n  a.conf: |\n    x=1\n'
    assert edited(text, "set", ("data", "b"), "p=1\nq=2\n") == text + "  b: |\n    p=1\n    q=2\n"


def test_a_list_lines_up_by_what_its_items_are() -> None:
    text = "- name: MODE   # never prod\n  value: a\n# for the exporter\n- name: PORT   # high\n  value: b\n- name: X   # x\n  value: c\n"
    f = loads(text)
    data = f.to_python()
    del data[0]
    data[0]["value"] = "z"
    f.root = data
    assert f.text == "# for the exporter\n- name: PORT   # high\n  value: z\n- name: X   # x\n  value: c\n"
    f = loads("- requests==1  # http\n- yaml==2  # data\n- ruff==3  # lint\n")
    f.root = ["yaml==3", "ruff==3"]
    assert f.text == "- yaml==3  # data\n- ruff==3  # lint\n"


def test_a_long_list_keeps_its_comments() -> None:
    f = loads("".join(f"- h{i}   # owner {i}\n" for i in range(20_000)))
    data = f.to_python()
    data.pop(0)
    data.insert(9000, "new")
    data.append("last")
    f.root = data
    assert f.diff(0).count("\n-") == 1
    assert f.diff(0).count("\n+") == 2 + 1


def test_duplicate_keys_when_the_caller_chose(seeds: int) -> None:
    r = random.Random(1)
    for _ in range(seeds):
        text = "".join(
            f"{r.choice('abc')}: {r.choice(['1', '{x: 1, x: 2}', '[1]', 'x # c'])}\n" for _ in range(r.randrange(1, 7))
        )
        which = r.choice(["first", "last"])
        f = loads(text, duplicate_keys=which)
        want = f.to_python()
        key = r.choice("abcd")
        what = r.randrange(4)
        if what == 0:
            want.pop(key, None)
            f.delete(key) if key in f else None
        elif what == 1:
            want[key] = r.randrange(5)
            f[key] = want[key]
        else:
            want[key] = r.choice([{"x": 3}, [1, 2], 7])
            if what == 3:
                want.pop(r.choice(sorted(want)))
            f.root = want
        assert f.to_python() == want, (text, which, key, what)
        assert loads(f.text, duplicate_keys=which).to_python() == want
    f = loads("a: 1\nb: 2\na: 3\n", duplicate_keys="last")
    with pytest.raises(AmbiguousError, match="twice"):
        f.rename("a", "c")


def test_many_reads_of_a_large_mapping_are_quick() -> None:
    f = loads("".join(f"k{i}:\n  v: {i}\n" for i in range(30_000)))
    start = time.perf_counter()
    assert sum(v["v"] for v in f.values()) == sum(range(30_000))
    assert time.perf_counter() - start < 5
    f["k29999"]["v"] = 0
    assert f["k29999"]["v"] == 0
    f = loads("a: {" + ", ".join(f"k{i}: {i}" for i in range(100)) + ", k5: x}\n")
    for _ in range(50):
        assert f["a"]["k99"] == 99
        with pytest.raises(AmbiguousError):
            f["a"]["k5"]
        with pytest.raises(KeyError):
            f["a"]["nope"]


def test_the_first_key_below_a_marker() -> None:
    assert edited("---\n", "set", "c", 2) == "---\nc: 2\n"
    with pytest.raises(PathError):
        loads("---\n").set("c.d", 2)


def test_a_number_sign_at_the_end_of_a_string_above_is_no_comment() -> None:
    text = "a: [\n 'x\n # y',\n b\n]\n"
    f = loads(text)
    assert f.comment("a[1]", above=True) is None
    f.set_comment("a[1]", "new", above=True)
    assert f.text == "a: [\n 'x\n # y',\n # new\n b\n]\n"
    assert edited(text, "delete", "a[1]", comments=True) == "a: [\n 'x\n # y'\n]\n"
    assert edited(text, "insert_at", "a", 1, "c") == "a: [\n 'x\n # y',\n c,\n b\n]\n"
