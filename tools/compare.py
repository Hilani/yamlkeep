"""Reads real files with yamlkeep, PyYAML and ruamel.yaml, and explains every difference.

python tools/get_corpus.py
python tools/compare.py            # the table in docs/compatibility.md
"""

from __future__ import annotations

import datetime
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml
from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

import yamlkeep  # noqa: E402

CORPUS = ROOT / "tests" / "corpus"


class Loader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):  # type: ignore[misc]
    """PyYAML that reads unknown tags as plain data, like yamlkeep."""


def _plain(loader: Any, suffix: str, node: Any) -> Any:
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_scalar(node)


Loader.add_multi_constructor("", _plain)


def files() -> list[Path]:
    """Real files, without Helm templates: those are text with {{ }} that only becomes YAML later."""
    out = []
    for p in sorted(CORPUS.rglob("*")):
        if p.suffix in (".yaml", ".yml") and "yaml-test-suite" not in p.parts and "templates" not in p.parts:
            out.append(p)
    return out


def with_pyyaml(data: bytes) -> Any:
    try:
        return list(yaml.load_all(data, Loader=Loader))
    except (yaml.YAMLError, ValueError) as e:
        return e


def with_ruamel(data: bytes) -> Any:
    y = YAML(typ="safe", pure=True)
    try:
        return list(y.load_all(data.decode("utf-8")))
    except Exception as e:
        return e


def with_yamlkeep(data: bytes) -> Any:
    try:
        return [d.to_python() for d in yamlkeep.loads(data).documents]
    except yamlkeep.YamlKeepError as e:
        return e


def differences(a: Any, b: Any) -> Iterator[str]:
    """Names of the differences between what yamlkeep (a) and another parser (b) read."""
    if type(a) is type(b):
        if isinstance(a, dict):
            other = dict(b)
            for k, v in a.items():
                if k in other and type(k) is type(next(x for x in other if x == k)):
                    yield from differences(v, other.pop(k))
                    continue
                twin = next((x for x in other if type(x) is not type(k) and _name(k, x) and _same_text(k, x)), None)
                if twin is None:
                    yield f"key {k!r} is missing"
                    continue
                yield "key: " + (_name(k, twin) or "?")
                yield from differences(v, other.pop(twin))
            for k in other:
                yield f"key {k!r} is extra"
        elif isinstance(a, list):
            if len(a) != len(b):
                yield "length"
            for x, y in zip(a, b):
                yield from differences(x, y)
        elif a != b and not (a != a and b != b):
            yield _name(a, b) or f"{a!r} / {b!r}"
        return
    yield _name(a, b) or f"{a!r} / {b!r}"


def _same_text(a: Any, b: Any) -> bool:
    return not isinstance(b, bool) or str(a).lower() in ("yes", "no", "on", "off", "y", "n")


def _name(a: Any, b: Any) -> str | None:
    if isinstance(a, str) and isinstance(b, bool):
        return "yes, no, on, off: a string in YAML 1.2, a boolean in YAML 1.1"
    if isinstance(a, str) and isinstance(b, (datetime.date, datetime.datetime)):
        return "dates: a string in YAML 1.2, a date in YAML 1.1"
    if isinstance(a, int) and isinstance(b, int) and not isinstance(a, bool):
        return "numbers like 0755: 755 in YAML 1.2, octal in YAML 1.1"
    if isinstance(a, str) and isinstance(b, int):
        return "numbers like 1:30 or 1_000: a string in YAML 1.2, a number in YAML 1.1"
    if isinstance(a, float) and isinstance(b, str):
        return "numbers like 1e3: a number in YAML 1.2, a string in YAML 1.1"
    if isinstance(a, int) and isinstance(b, str):
        return "numbers like 08 or 0o7: a number in YAML 1.2, a string in YAML 1.1"
    if isinstance(a, str) and isinstance(b, bytes):
        return "!!binary: text in yamlkeep, bytes elsewhere"
    return None


def main() -> int:
    paths = files()
    print(f"{len(paths)} files, {sum(p.stat().st_size for p in paths) / 1e6:.1f} MB")
    for label, reader in (("PyYAML", with_pyyaml), ("ruamel.yaml", with_ruamel)):
        same = only_mine = only_theirs = neither = differ = 0
        names: Counter[str] = Counter()
        where: dict[str, Path] = {}
        for p in paths:
            data = p.read_bytes()
            mine, theirs = with_yamlkeep(data), reader(data)
            if isinstance(mine, Exception) or isinstance(theirs, Exception):
                neither += isinstance(mine, Exception) and isinstance(theirs, Exception)
                if isinstance(mine, Exception) and not isinstance(theirs, Exception):
                    only_theirs += 1
                    print(f"  only {label} reads {p.relative_to(CORPUS)}: {mine}")
                elif not isinstance(mine, Exception):
                    only_mine += 1
                    print(
                        f"  only yamlkeep reads {p.relative_to(CORPUS)}: {type(theirs).__name__}: {' '.join(str(theirs).split())[:110]}"
                    )
                continue
            found = list(differences(mine, theirs))
            same += not found
            differ += bool(found)
            for n in found:
                names[n] += 1
                where.setdefault(n, p)
        print(
            f"\n{label}: {same} the same, {differ} with differences, {neither} read by neither, {only_mine} only by yamlkeep, {only_theirs} only by {label}"
        )
        for n, count in names.most_common():
            print(f"  {count:6}  {n}   (first in {where[n].relative_to(CORPUS)})")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
