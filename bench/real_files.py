"""Changes one value in each real file that tools/get_corpus.py downloads, and counts the changed lines.

    python bench/real_files.py [--write]        --write puts the table into docs/real-files.md

The value is picked at random, but the same in every run: a number gets one more, a text gets an x at its
end. Takes a few minutes, most of them for ruamel.yaml.
"""

from __future__ import annotations

import argparse
import random
import statistics
import sys
from pathlib import Path
from typing import Any

import diff as one

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "python"))

import yamlkeep  # noqa: E402

CORPUS = ROOT / "tests" / "corpus"
NAMES = {
    "yamlkeep": {},
    "ruamel.yaml, default settings": {},
    "with `preserve_quotes=True`, `width=4096`": {"careful": True},
    "and with `indent(mapping=2, sequence=4, offset=2)`": {"careful": True, "tuned": True},
}


def leaves(value: Any, path: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    """The places of all short texts and whole numbers."""
    if isinstance(value, dict):
        return [p for k, v in value.items() if isinstance(k, str) for p in leaves(v, (*path, k))]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in leaves(v, (*path, i))]
    short = isinstance(value, str) and "\n" not in value and 0 < len(value) < 60
    return [path] if path and (short or type(value) is int) else []


def edit(text: str, name: str) -> tuple[tuple[Any, ...], Any, str] | None:
    """A place, its new value, and the text that yamlkeep makes. None when a file has nothing to change."""
    try:
        file = yamlkeep.loads(text)
        data = file.documents[0].to_python() if file.documents else None
    except yamlkeep.YamlKeepError:
        return None
    places = leaves(data)
    random.Random(name).shuffle(places)
    for path in places:
        old = file.documents[0].at(path)
        new = old + 1 if type(old) is int else old + "x"
        try:
            file.documents[0].set(path, new)
        except yamlkeep.AmbiguousError:  # it comes through an alias
            continue
        return path, new, file.text
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    write = parser.parse_args().write
    if not CORPUS.exists():
        raise SystemExit("run `python tools/get_corpus.py` first")
    counts: dict[str, list[int]] = {name: [] for name in NAMES}
    for p in sorted(CORPUS.rglob("*.y*ml")):
        name = p.relative_to(CORPUS).as_posix()
        # Helm templates are only YAML after they are filled in.
        if "yaml-test-suite" in p.parts or "templates" in p.parts:
            continue
        text = p.read_bytes().decode("utf-8")
        found = edit(text, name)
        if found is None:
            continue
        path, new, ours = found
        try:
            results = [one.with_ruamel(text, path, new, **options) for options in list(NAMES.values())[1:]]
        except Exception as e:
            print(f"ruamel.yaml cannot do it: {name}: {type(e).__name__}", file=sys.stderr)
            continue
        for title, after in zip(NAMES, [ours, *results]):
            counts[title].append(one.compare(text, after)[1])
    total = len(counts["yamlkeep"])
    lines = [
        "| | Files with one changed line | Median | Average | Most |",
        "|---|---|---|---|---|",
    ]
    for title, numbers in counts.items():
        single = sum(n <= 1 for n in numbers)
        lines.append(
            f"| {title} | {single} of {total} ({100 * single / total:.0f}%) | {statistics.median(numbers):g} | "
            f"{statistics.mean(numbers):.1f} | {max(numbers)} |"
        )
    table = "\n".join(lines)
    print(table)
    if write:
        (ROOT / "docs" / "real-files.md").write_text(
            "# One changed value in real files\n\nHow many lines change when one value changes. Made by "
            "`python bench/real_files.py --write`.\n\n" + table + "\n\n"
            f"The {total} files come from the repositories in [tools/get_corpus.py](../tools/get_corpus.py): Kubernetes, Helm, "
            "GitHub Actions, docker-compose, dbt, OpenAPI and Ansible. In each, the script picks one short text or whole number "
            "at random, but the same in every run. A number gets one more, and a text gets an `x` at its end.\n\n"
            "For ruamel.yaml, the settings that fit one file do not fit the next one: the `indent()` of the last row is right for "
            "lists that are indented below their key, and wrong for those that are not.\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
