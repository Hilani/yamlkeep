"""Real files from public repositories: Kubernetes, Helm, GitHub Actions, docker-compose, dbt, OpenAPI, Ansible."""

from __future__ import annotations

import random
import sys
from pathlib import Path
from typing import Any

import gen
import yaml
from model import same, text_lines

import yamlkeep

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import compare  # noqa: E402


def real_files(corpus: Path) -> list[Path]:
    paths = compare.files()
    assert len(paths) > 1000
    return paths


def test_same_data_as_other_parsers(corpus: Path) -> None:
    """Every difference must be one of the known ones between YAML 1.2 and 1.1."""
    for p in real_files(corpus):
        data = p.read_bytes()
        mine, theirs = compare.with_yamlkeep(data), compare.with_pyyaml(data)
        if isinstance(mine, yamlkeep.AmbiguousError):
            assert "twice" in str(mine), p  # PyYAML takes the last of two equal keys and says nothing
            continue
        assert isinstance(mine, Exception) == isinstance(theirs, Exception), (p, mine if isinstance(mine, Exception) else theirs)
        if not isinstance(mine, Exception):
            assert not [d for d in compare.differences(mine, theirs) if "YAML 1.2" not in d], p


def test_one_value_one_line(corpus: Path) -> None:
    """In every file, change some values one at a time. The diff must be exactly the changed line."""
    r = random.Random(5)
    changed = 0
    for p in real_files(corpus):
        try:
            file = yamlkeep.load(p)
            documents = file.documents
            before = [d.to_python() for d in documents]
        except yamlkeep.YamlKeepError:
            continue
        assert file.to_bytes() == p.read_bytes()
        original = file.text
        for i, doc in enumerate(documents):
            spots = [s for s in gen.paths(before[i]) if s and not isinstance(at(before[i], s), (dict, list))]
            for path in r.sample(spots, min(4, len(spots))):
                value = r.choice(["changed", "no", "1.10", 7, True, "a: b"])
                first, last = doc.lines(path)
                old_value = at(before[i], path)
                try:
                    did = doc.set(path, value)
                except yamlkeep.AmbiguousError:
                    assert "*" in original or "<<" in original
                    continue
                if not did:
                    assert same(old_value, value)
                    continue
                a, b = text_lines(original), text_lines(file.text)
                assert a[: first - 1] == b[: first - 1], (p, path)
                assert a[last:] == b[len(b) - len(a) + last :], (p, path)
                assert first == last or len(b) <= len(a), (p, path)
                if first == last:
                    assert len(a) == len(b), (p, path)
                assert same(doc.at(path), value)
                changed += 1
                doc.set(path, old_value)
                assert same(doc.at(path), old_value)
                file = yamlkeep.loads(original)
                doc = file.documents[i]
    assert changed > 3000


def test_edited_files_mean_the_same_to_pyyaml(corpus: Path) -> None:
    r = random.Random(6)
    for p in r.sample(real_files(corpus), 300):
        data = p.read_bytes()
        theirs = compare.with_pyyaml(data)
        if isinstance(theirs, Exception) or len(theirs) != 1 or not isinstance(theirs[0], dict):
            continue
        try:
            file = yamlkeep.loads(data)
            file["new key"] = {"list": [1, "no", {"a": None}], "text": "x\ny\n"}
        except yamlkeep.YamlKeepError:
            continue
        again = yaml.load(file.text, Loader=compare.Loader)
        assert again.pop("new key") == {"list": [1, "no", {"a": None}], "text": "x\ny\n"}, p
        assert repr(again) == repr(theirs[0]), p


def at(data: Any, path: tuple[Any, ...]) -> Any:
    for step in path:
        data = data[step]
    return data
