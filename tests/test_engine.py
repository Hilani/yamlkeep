"""Handles, memory and threads."""

from __future__ import annotations

import gc
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import yamlkeep
from yamlkeep import _engine

TEXT = "a: 1 # c\nlist:\n" + "".join(f"  - name: item {i}\n    value: {i}\n" for i in range(200))


def test_a_closed_or_forged_handle_is_refused() -> None:
    f = yamlkeep.loads(TEXT)
    handle = f._text._handle
    f._text.close()
    f._text.close()
    with pytest.raises(yamlkeep.EngineError, match="closed"):
        f["a"]
    for forged in (0, 1, handle, handle + 1, 2**64 - 1, 12345678901234567):
        assert _engine._lib.yk_status(forged) == -1
        assert _engine._lib.yk_text(forged) == -1
        assert _engine._lib.yk_close(forged) == 2


def memory() -> int:
    """Memory of this process in KB."""
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1])
    raise AssertionError


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")
def test_no_leak() -> None:
    def work(n: int) -> None:
        for i in range(n):
            f = yamlkeep.loads(TEXT)
            f["a"] = i + 2
            f["list"].append({"x": [1, 2, "a\nb\n"]})
            del f["list"][0]
            f.to_python()
            for bad in ("list.nothing", "list[999]"):
                with pytest.raises(yamlkeep.PathError):
                    f.at(bad)
            with pytest.raises(yamlkeep.YamlSyntaxError):
                yamlkeep.loads("a: [" + TEXT)

    work(300)
    gc.collect()
    before = memory()
    work(3000)
    gc.collect()
    assert memory() - before < 4000


def test_many_threads_with_their_own_files() -> None:
    def work(n: int) -> str:
        f = yamlkeep.loads(TEXT)
        for i in range(50):
            f["a"] = n * 1000 + i
            f["list"][i]["value"] = "x"
        return f.text

    with ThreadPoolExecutor(8) as pool:
        texts = list(pool.map(work, range(32)))
    for n, text in enumerate(texts):
        assert text.startswith(f"a: {n * 1000 + 49} # c\n")
        assert text.count("value: x") == 50


def test_threads_that_share_one_file() -> None:
    """They wait for each other: every edit is complete, and none is lost."""
    f = yamlkeep.loads("n:\n" + "".join(f"  k{i}: 0\n" for i in range(8)))
    errors: list[Exception] = []

    def work(k: int) -> None:
        try:
            for i in range(200):
                f.set(("n", f"k{k}"), i + 1)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=work, args=(k,)) for k in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert f.to_python() == {"n": {f"k{i}": 200 for i in range(8)}}


def test_deep_nesting_in_a_small_stack() -> None:
    old = threading.stack_size(512 * 1024)
    try:
        out: list[object] = []

        def work() -> None:
            f = yamlkeep.loads("".join(" " * i + "a:\n" for i in range(199)), max_depth=200)
            f.set(["a"] * 199, [1])
            out.append(f.at(["a"] * 199).to_python())
            data = inner = f.to_python()
            for _ in range(198):
                inner = inner["a"]
            inner["a"] = [2]
            f.root = data
            f["b"] = f["a"]
            assert f.at(["b"] + ["a"] * 198) == [2]
            chain = "a0: &a0 {x: 1}\n" + "".join(f"a{i}: &a{i} {{<<: *a{i - 1}}}\n" for i in range(1, 1000))
            g = yamlkeep.loads(chain)
            assert g.at("a90.x") == 1
            for read in (lambda: g.at("a999.x"), lambda: g.at("a999").to_python()):
                with pytest.raises(yamlkeep.LimitError):
                    read()
            with pytest.raises(yamlkeep.LimitError):
                yamlkeep.loads("- " * 100_000, max_depth=10**6)

        t = threading.Thread(target=work)
        t.start()
        t.join()
        assert out == [[1]]
    finally:
        threading.stack_size(old)


def test_hash_tables_cannot_be_attacked() -> None:
    """100,000 keys and anchors stay fast. The tables have a random seed."""
    import time

    text = "".join(f"key{i}: &anchor{i} {i}\n" for i in range(100_000))
    start = time.perf_counter()
    f = yamlkeep.loads(text)
    assert len(f.to_python()) == 100_000
    f["key99999"] = "x"
    assert time.perf_counter() - start < 5


def nested_keys(inside: str, levels: int) -> str:
    text = "x"
    for _ in range(levels):
        text = inside.replace("KEY", text)
    return text


@pytest.mark.parametrize(
    "text",
    [
        # A mapping that is a key of itself once used up the stack.
        "&x {<<: {a: 1}, *x : 1}",
        "&x {? *x : *x}",
        "&x {? *x : 1, ? [*x] : 2, <<: {b: 1}}",
        "&x [{*x : 1, a: 2}]",
        "&x {<<: [*x, *x], ? *x : 1}",
        # Each level looked at the levels below it more than once.
        nested_keys("{<<: {}, ? KEY : 1}", 49),
        nested_keys("{a: 1, b: 1, c: 1, d: 1, e: 1, f: 1, g: 1, h: 1, ? KEY : 1}", 49),
        nested_keys("{? KEY : 1, b: 2}", 49),
        nested_keys("{? [KEY] : 1, ? [1] : 2}", 24),
        "- &m0 {a: 1}\n" + "".join(f"- &m{i} {{<<: *m{i - 1}, ? {{? *m{i - 1} : 2}} : 1}}\n" for i in range(1, 60)),
    ],
)
def test_keys_that_hold_keys(text: str) -> None:
    old = threading.stack_size(512 * 1024)
    done: list[str] = []

    def work() -> None:
        f = yamlkeep.loads(text, max_depth=200)
        for name, use in {
            "read": f.to_python,
            "copy": lambda: f.set("copy", f.root) if isinstance(f.root, yamlkeep.Map) else f.append((), f.root),
            "list": lambda: list(f.root),
            "assign": lambda: f.set((), {"q": 1} if isinstance(f.root, yamlkeep.Map) else [1]),
        }.items():
            try:
                use()
            except (yamlkeep.LimitError, yamlkeep.UnsupportedError, yamlkeep.AmbiguousError):
                pass
            done.append(name)

    try:
        start = time.perf_counter()
        t = threading.Thread(target=work)
        t.start()
        t.join()
        assert done == ["read", "copy", "list", "assign"]
        assert time.perf_counter() - start < 5
    finally:
        threading.stack_size(old)


def test_small_keys_that_are_collections_still_work() -> None:
    f = yamlkeep.loads("? [1, 2]\n: a\n? [1, 2, [3]]\n: b\n<<: {c: 1}\n")
    assert f.to_python() == {(1, 2): "a", (1, 2, (3,)): "b", "c": 1}
    with pytest.raises(yamlkeep.AmbiguousError, match="twice"):
        yamlkeep.loads("? [1, 2]\n: a\n? [0x1, 2]\n: b\n").to_python()
