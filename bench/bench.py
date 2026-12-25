"""Times yamlkeep, ruamel.yaml and PyYAML on the same files, and writes docs/benchmarks.md.

    python bench/bench.py [--write]

What is timed is what a user waits for: change one value in a file and get the new text. For PyYAML
this means load and dump, which loses all comments; it is here only as a yardstick for speed.
"""

from __future__ import annotations

import argparse
import io
import platform
import sys
import time
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

import yaml
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "python"))

import yamlkeep  # noqa: E402

ITEM = """\
- apiVersion: apps/v1
  kind: Deployment   # number {n}
  metadata:
    name: "web-{n}"
    labels: {{app: web, tier: front}}
  spec:
    replicas: 3
    paused: false
"""


def text_of(size: int) -> str:
    """A list of small Kubernetes-like objects of about this many bytes."""
    out = []
    length = 0
    while length < size:
        out.append(ITEM.format(n=len(out)))
        length += len(out[-1])
    return "".join(out)


def with_yamlkeep(text: str) -> str:
    file = yamlkeep.loads(text)
    file[0]["spec"]["replicas"] = 5
    return file.text


def with_ruamel(text: str) -> str:
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    data = y.load(text)
    data[0]["spec"]["replicas"] = 5
    out = io.StringIO()
    y.dump(data, out)
    return out.getvalue()


def with_pyyaml(text: str) -> str:
    data = yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    data[0]["spec"]["replicas"] = 5
    return str(yaml.dump(data, Dumper=getattr(yaml, "CSafeDumper", yaml.SafeDumper), sort_keys=False))


def best(run: Callable[[str], Any], text: str, least: float = 1.0) -> float:
    """The best of several runs, in milliseconds."""
    times: list[float] = []
    while (sum(times) < least and len(times) < 200) or len(times) < 3:
        start = time.perf_counter()
        run(text)
        times.append(time.perf_counter() - start)
    return min(times) * 1000


def changed_lines(before: str, after: str) -> int:
    import difflib

    return sum(
        line.startswith("+") and not line.startswith("+++")
        for line in difflib.unified_diff(before.splitlines(), after.splitlines(), n=0)
    )


def show(ms: float) -> str:
    return f"{ms:.2f} ms" if ms < 10 else f"{ms:.0f} ms" if ms < 1000 else f"{ms / 1000:.1f} s"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="write docs/benchmarks.md")
    args = parser.parse_args()
    rows = []
    for size in (2_000, 14_000, 57_000, 364_000):
        text = text_of(size)
        a, b, c = best(with_yamlkeep, text), best(with_ruamel, text), best(with_pyyaml, text)
        rows.append(
            (
                len(text),
                a,
                b,
                c,
                changed_lines(text, with_yamlkeep(text)),
                changed_lines(text, with_ruamel(text)),
                changed_lines(text, with_pyyaml(text)),
            )
        )
    out = "| File | yamlkeep | ruamel.yaml | PyYAML with libyaml | Lines changed by yamlkeep | by ruamel.yaml | by PyYAML |\n|---|---|---|---|---|---|---|\n"
    for n, a, b, c, x, y, z in rows:
        out += f"| {n / 1000:.0f} KB | {show(a)} | {show(b)} ({b / a:.0f}x) | {show(c)} ({c / a:.0f}x) | {x} | {y} | {z} |\n"
    bulk = text_of(364_000)
    file = yamlkeep.loads(bulk)
    data = file.to_python()
    for item in data:
        item["spec"]["replicas"] = 7
    start = time.perf_counter()
    file.root = data
    many = time.perf_counter() - start
    versions = f"yamlkeep {yamlkeep.__version__}, ruamel.yaml {version('ruamel.yaml')}, PyYAML {version('PyYAML')}, Python {platform.python_version()}, {platform.system()} {platform.machine()}"
    out += f"\nThe best of several runs. {versions}.\n\nChanging {len(data)} values in the largest file at once took {show(many * 1000)}.\n"
    print(out)
    if args.write:
        head = "# Benchmarks\n\nTime to load a file, change one value and get the new text. Made by `python bench/bench.py --write`.\n\nruamel.yaml runs with `preserve_quotes=True` and `width=4096`, as its users do to keep quotes and long lines. The test file has the indentation that ruamel.yaml writes, so it also changes one line only. PyYAML cannot keep comments; it is here as a yardstick for speed.\n\n"
        (ROOT / "docs" / "benchmarks.md").write_text(head + out, encoding="utf-8")


if __name__ == "__main__":
    main()
