"""Handles, memory and threads."""

from __future__ import annotations

import gc
import sys
import threading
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
