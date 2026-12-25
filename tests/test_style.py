"""Exact results: new text must look like the text around it."""

from __future__ import annotations

from typing import Any

import pytest

from yamlkeep import loads

SET = [
    # Line breaks stay what they are.
    ("a: 1\r\nb: 2\r\n", ("c",), {"d": [1]}, "a: 1\r\nb: 2\r\nc:\r\n  d:\r\n    - 1\r\n"),
    ("a: 1\r\nb: 2", ("c",), 3, "a: 1\r\nb: 2\r\nc: 3"),
    ("a: |\r\n  x\r\nb: 1\r\n", ("a",), "p\nq\n", "a: |\r\n  p\r\n  q\r\nb: 1\r\n"),
    # Indentation, the place of dashes and the space behind them come from the file.
    (
        "a:\n    b:\n        c: 1\n",
        ("a", "d"),
        {"e": {"f": 1}},
        "a:\n    b:\n        c: 1\n    d:\n        e:\n            f: 1\n",
    ),
    ("a:\n- 1\nb:\n  c: 1\n", ("d",), [1, [2, 3]], "a:\n- 1\nb:\n  c: 1\nd:\n- 1\n- - 2\n  - 3\n"),
    (
        "a:\n  - 1\nb:\n  c: 1\n",
        ("d",),
        [{"x": 1, "y": 2}],
        "a:\n  - 1\nb:\n  c: 1\nd:\n  - x: 1\n    'y': 2\n".replace("'", '"'),
    ),
    ("-   a: 1\n", (0, "b"), 2, "-   a: 1\n    b: 2\n"),
    # Quotes: the same as before, else the same as nearby.
    ("a: 'x'\nb: y1\n", ("a",), "it's", "a: 'it''s'\nb: y1\n"),
    ('a: "x"\n', ("a",), 'say "hi"', 'a: "say \\"hi\\""\n'),
    ("a: 'x'\n", ("a",), "tab\there\n", 'a: "tab\\there\\n"\n'),
    ("a: ['x', 'z1']\n", ("a", 0), 5, "a: [5, 'z1']\n"),
    ("a: 'x'\nb: 'z1'\n", ("c",), "w1", "a: 'x'\nb: 'z1'\nc: 'w1'\n"),
    ("a: x\nb: 'no'\n", ("c",), "yes", "a: x\nb: 'no'\nc: 'yes'\n"),
    ("a: x\n", ("a",), "2001-12-14", 'a: "2001-12-14"\n'),
    ("a: x\n", ("a",), "2001-12-14 10:00:00", 'a: "2001-12-14 10:00:00"\n'),
    ("a: x\n", ("a",), "2001-12-14x", "a: 2001-12-14x\n"),
    ('{"a": 1, "b": {"c": "x"}}\n', ("b", "d"), [True, None, "z1"], '{"a": 1, "b": {"c": "x", "d": [true, null, "z1"]}}\n'),
    ('{"a":1}', ("b",), 2, '{"a":1, "b": 2}'),
    ('{\n  "a": 1\n}\n', ("b",), {}, '{\n  "a": 1,\n  "b": {}\n}\n'),
    # Booleans keep their capitals.
    ("a: True\n", ("a",), False, "a: False\n"),
    ("a: FALSE\n", ("a",), True, "a: TRUE\n"),
    # Brackets with spaces, commas at the end, and comments inside.
    ("a: { b: 1 }\n", ("a", "c"), {"d": 1}, "a: { b: 1, c: { d: 1 } }\n"),
    ("a: [ 1 ]\n", ("a",), [1, 2], "a: [ 1, 2 ]\n"),
    ("a: [\n  1, # one\n  2, # two\n]\n", ("a",), [1, 2, 3], "a: [\n  1, # one\n  2, # two\n  3,\n]\n"),
    ("a: [\n  1, # one\n  2 # two\n]\n", ("a",), [1, 2, 3], "a: [\n  1, # one\n  2, # two\n  3\n]\n"),
    ("a: [\n  1, # one\n  2 # two\n]\n", ("a",), [1], "a: [\n  1 # one\n]\n"),
    ("a: [\n  # none\n]\n", ("a",), [1], "a: [\n  # none\n  1\n]\n"),
    # Comments behind and below.
    ("a: 1 # c\nb: 2\n", ("a",), {"x": 1}, "a: # c\n  x: 1\nb: 2\n"),
    ("a:\n  x: 1\n  # in a\n# about b\nb: 2\n", ("a",), 5, "a: 5\n# about b\nb: 2\n"),
    ("a:\n  # about 1\n  1\nb: 2\n", ("a",), [1], "a:\n  # about 1\n  - 1\nb: 2\n"),
    ("a: # c\n  {}\n", ("a", "k"), 1, "a: # c\n  k: 1\n"),
    ("-                    x\n", (0,), [1, 2], "- - 1\n  - 2\n"),
    ("-\tx\n", (0,), {"b": 1, "c": 2}, "- b: 1\n  c: 2\n"),
    ("-                    b: 1\n", (0,), [1, 2], "- - 1\n  - 2\n"),
    # Text with several lines.
    ("a: 1\nb: 2\n", ("a",), "p\n  q\n\nr\n", "a: |\n  p\n    q\n\n  r\nb: 2\n"),
    ("a: 1\n", ("a",), "\tp\nq", "a: |2-\n  \tp\n  q\n"),
    ("a: 1\n", ("a",), "x\n\n", "a: |+\n  x\n\n"),
    ("a: >-\n  x\n  y1\n", ("a",), "p q\nr", "a: >-\n  p q\n\n  r\n"),
    ("a: >\n  x\n", ("a",), " p\nq\n", "a: |2\n   p\n  q\n"),
    # Large and small numbers that YAML 1.1 would take for text.
    ("a: 1\n", ("a",), 1e30, "a: 1.0e+30\n"),
]


@pytest.mark.parametrize("before, path, value, after", SET)
def test_set(before: str, path: tuple[Any, ...], value: Any, after: str) -> None:
    f = loads(before)
    f.set(path, value)
    assert f.text == after
    assert f.at(path) == value


DELETE = [
    ("a: [1, 2, 3]\n", ("a", 0), "a: [2, 3]\n"),
    ("a: [1, 2, 3,]\n", ("a", 2), "a: [1, 2,]\n"),
    ("a: {b: 1, c: 2}\n", ("a", "c"), "a: {b: 1}\n"),
    ("a: {b: 1}\n", ("a", "b"), "a: {}\n"),
    ("a: [\n  1, # one\n  2, # two\n]\n", ("a", 0), "a: [\n  2, # two\n]\n"),
    ("a:\n  b: 1 # b\n  # end of a\nc: 1\n", ("a",), "c: 1\n"),
    ("a: 1\n\nb: 2\n\nc: 3\n", ("b",), "a: 1\n\n\nc: 3\n"),
    ("a:\n  - 1 # one\n", ("a", 0), "a: []\n"),
    ("a: &x\n  b: 1\n", ("a", "b"), "a: &x {}\n"),
    ("- - 1\n  - 2\n- 3\n", (0, 0), "- - 2\n- 3\n"),
    ("a: 1", ("a",), "{}"),
    ("a: |\n  x\n", ("a",), "{}\n"),
    ("---\na: 1\n...\n", ("a",), "---\n{}\n...\n"),
]


@pytest.mark.parametrize("before, path, after", DELETE)
def test_delete(before: str, path: tuple[Any, ...], after: str) -> None:
    f = loads(before)
    f.delete(path)
    assert f.text == after


def test_delete_with_comments() -> None:
    f = loads("# file\n\n# about a\n# more\na: 1\nb: 2\n")
    f.delete("a", comments=True)
    assert f.text == "# file\n\nb: 2\n"


INSERT = [
    ("a:\n  - 1\n  # about 2\n  - 2\n", 1, "a:\n  - 1\n  - 9\n  # about 2\n  - 2\n"),
    ("a:\n  # about 1\n  - 1\n", 0, "a:\n  - 9\n  # about 1\n  - 1\n"),
    ("a:\n  - 1 # one\n  # - 2\n\nb: 1\n", 1, "a:\n  - 1 # one\n  # - 2\n  - 9\n\nb: 1\n"),
    ("a:\n- 1\n# about b\nb: 1\n", 1, "a:\n- 1\n- 9\n# about b\nb: 1\n"),
    ("a: [1, 2]\n", 0, "a: [9, 1, 2]\n"),
    ("a: [1, 2]\n", 5, "a: [1, 2, 9]\n"),
    ("a: [1, 2]\n", -1, "a: [1, 9, 2]\n"),
    ("a: [\n  1,\n  2\n]\n", 1, "a: [\n  1,\n  9,\n  2\n]\n"),
    ("a: []\n", 0, "a:\n  - 9\n"),
]


@pytest.mark.parametrize("before, index, after", INSERT)
def test_insert(before: str, index: int, after: str) -> None:
    f = loads(before)
    f["a"].insert(index, 9)
    assert f.text == after


RENAME = [
    ("a: 1 # c\n", "a", "b1", "b1: 1 # c\n"),
    ("'a': 1\n", "a", "b1", "'b1': 1\n"),
    ("a: 1\n", "a", "no", '"no": 1\n'),
    ('{"a":1}', "a", "b1", '{"b1":1}'),
    ("a: 1\n", "a", 80, "80: 1\n"),
    ("? a\n: 1\n", "a", "b1", "? b1\n: 1\n"),
    ("&x a: *x\n", "a", "b1", "&x b1: *x\n"),
]


@pytest.mark.parametrize("before, old, new, after", RENAME)
def test_rename(before: str, old: Any, new: Any, after: str) -> None:
    f = loads(before)
    f.rename((old,), new)
    assert f.text == after


def test_own_keys_win_over_merged_ones_wherever_they_stand() -> None:
    f = loads("a: &a {x: 1, y1: 1}\nb: &b {x: 2, z1: 2}\nc: {x: 3, <<: *a}\nd: {<<: *a, x: 3}\ne: {<<: [*b, *a]}\n")
    assert f["c"].to_python() == f["d"].to_python() == {"x": 3, "y1": 1}
    assert f["e"].to_python() == {"x": 2, "y1": 1, "z1": 2}
    assert f["e"]["x"] == 2
    assert f["e"]["y1"] == 1
    assert len(f["e"]) == 3


def test_numbers_and_escapes_are_read_as_yaml_1_2() -> None:
    f = loads('[012, 0o14, +5, -0, 0xff, .5, 5., 1e3, "\\ud83d\\ude00", "\\x41\\u00e9", !!str 5, 0xffffffffffffffffff]')
    assert f.to_python() == [12, 12, 5, 0, 255, 0.5, 5.0, 1000.0, "😀", "Aé", "5", 0xFFFFFFFFFFFFFFFFFF]
