"""Damages YAML and edits it, for as long as you like, and stops when it finds a bug.

    python tools/fuzz.py --minutes 60 [--jobs 2] [--seed 1] [--bugs 1]

Five kinds of input: pieces of YAML in random order, random well-formed files, random files with
random bytes changed, real files (when tools/get_corpus.py has run) with random bytes changed, and
knots of anchors, aliases and merge keys.
Every input is parsed, read and edited a few times. Allowed are only a correct result or one of the
documented errors. A crash, a hang, an `EngineError` or changed data is a bug: it is written to
fuzz-failures/ and the run ends with status 1.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import random
import signal
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path += [str(ROOT / "tests"), str(ROOT / "python")]

import gen  # noqa: E402
import model  # noqa: E402
import soup  # noqa: E402
import yamlkeep  # noqa: E402

KINDS = ["pieces", "files", "damaged", "real", "knots"]
BYTES = [
    b"\n",
    b" ",
    b"  ",
    b"\t",
    b":",
    b": ",
    b"- ",
    b"#",
    b" #",
    b"'",
    b'"',
    b"[",
    b"]",
    b"{",
    b"}",
    b",",
    b"|",
    b">",
    b"&a ",
    b"*a",
    b"!",
    b"\\",
    b"\r",
    b"\x00",
    b"\xff",
    b"\xc3",
    b"\xef\xbb\xbf",
    b"---\n",
    b"...\n",
    b"? ",
    b"%",
    b"<<: *a\n",
]


def damage(r: random.Random, data: bytes) -> bytes:
    out = bytearray(data)
    for _ in range(r.choice([1, 1, 2, 5, 20])):
        at = r.randrange(len(out) + 1)
        how = r.random()
        if how < 0.4:
            out[at:at] = r.choice(BYTES)
        elif how < 0.7:
            del out[at : at + r.choice([1, 1, 2, 10])]
        elif how < 0.85:
            to = r.randrange(len(out) + 1)
            piece = out[at : at + r.randrange(1, 40)]
            out[to:to] = piece
        elif out:
            out[at % len(out)] = r.randrange(256)
    return bytes(out)


def attempt(data: bytes, r: random.Random) -> str:
    """Parses, reads and edits. Raises AssertionError for anything that is not documented."""
    try:
        file = yamlkeep.loads(data, max_alias_nodes=20_000)
    except (yamlkeep.YamlSyntaxError, yamlkeep.LimitError, yamlkeep.UnsupportedError):
        return "refused"
    assert file.to_bytes() == data, "rule 1"
    did = "read"
    for _ in range(3):
        choice = soup.edit(r, file)
        if choice is None:
            continue
        name, run = choice
        before = file.to_bytes()
        try:
            run()
        except yamlkeep.EngineError as e:
            raise AssertionError(f"{name}: {e}\n{before!r}") from e
        except (yamlkeep.YamlKeepError, ValueError):
            assert file.to_bytes() == before, f"a refused edit changed the text: {name}"
            continue
        did = "edited"
        again = yamlkeep.loads(file.to_bytes(), max_alias_nodes=20_000)
        assert again._text.events() == file._text.events(), f"new parse: {name}\n{before!r}"
    return did


def worker(kind: str, first: int, count: int, real: list[str], result: Any) -> None:
    signal.alarm(120)  # a hang ends the process, and the parent sees it
    seen: Counter[str] = Counter()
    for seed in range(first, first + count):
        result.put(("at", kind, seed))
        r = random.Random(f"{kind}{seed}")
        try:
            if kind == "pieces":
                seen[soup.check(seed)] += 1
            elif kind == "files":
                seen.update(model.check(seed))
            elif kind == "knots":
                seen[attempt(soup.knots(r).encode(), r)] += 1
            else:
                text = (
                    gen.Gen(seed).file().encode()
                    if kind == "damaged"
                    else Path(r.choice(real)).read_bytes()[: r.choice([500, 5000, 50_000])]
                )
                seen[attempt(damage(r, text), r)] += 1
        except Exception as e:
            result.put(("bug", kind, seed, f"{type(e).__name__}: {e}"))
            return
    result.put(("done", kind, dict(seen)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--minutes", type=float, default=1)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--seed", type=int, default=1, help="where the random numbers start; the same seed gives the same inputs")
    parser.add_argument("--bugs", type=int, default=1, help="stop after this many")
    args = parser.parse_args()
    corpus = ROOT / "tests" / "corpus"
    real = [str(p) for p in sorted(corpus.rglob("*.y*ml")) if p.stat().st_size < 300_000]
    kinds = [k for k in KINDS if real or k != "real"]
    sizes = {"pieces": 20_000, "files": 1_000, "damaged": 2_000, "real": 500, "knots": 2_000}
    end = time.monotonic() + args.minutes * 60
    start = time.monotonic()
    total: dict[str, Counter[str]] = {k: Counter() for k in kinds}
    cases: Counter[str] = Counter()
    bugs = 0
    turn = 0
    running: list[tuple[Any, Any, str, list[Any]]] = []
    while running or (time.monotonic() < end and bugs < args.bugs):
        while len(running) < args.jobs and time.monotonic() < end and bugs < args.bugs:
            kind = kinds[turn % len(kinds)]
            first = args.seed * 10**9 + (turn // len(kinds)) * sizes[kind]
            queue: Any = mp.get_context("fork").SimpleQueue()
            process = mp.get_context("fork").Process(target=worker, args=(kind, first, sizes[kind], real, queue))
            process.start()
            running.append((process, queue, kind, [None]))
            turn += 1
        for item in list(running):
            process, queue, kind, last = item
            alive = process.is_alive()
            finished = False
            while not queue.empty():
                message = queue.get()
                if message[0] == "at":
                    last[0] = message[2]
                    cases[kind] += 1
                elif message[0] == "done":
                    total[kind].update(message[2])
                    finished = True
                else:
                    bugs += 1
                    finished = True
                    save(kind, message[2], message[3])
            if not alive or finished:
                process.join()
                if not finished:
                    bugs += 1
                    save(kind, last[0], f"the process ended with {process.exitcode} (a crash, or -14 for a hang)")
                running.remove(item)
        time.sleep(0.01)
    print(f"{(time.monotonic() - start) / 60:.1f} minutes, {sum(cases.values())} inputs, {bugs} bugs")
    for kind in kinds:
        print(f"  {kind:8} {cases[kind]:9} inputs: {dict(total[kind].most_common())}")
    return 1 if bugs else 0


def save(kind: str, seed: int, text: str) -> None:
    folder = ROOT / "fuzz-failures"
    folder.mkdir(exist_ok=True)
    (folder / f"{kind}-{seed}.json").write_text(json.dumps({"kind": kind, "seed": seed, "error": text}, indent=1))
    print(f"BUG {kind} {seed}: {text[:1500]}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
