"""The official yaml-test-suite, release 2022-01-17."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python"))
import yamlkeep

# The suite expects a line break at the end of these two texts, although there is none: the last line
# has only spaces. PyYAML, libyaml and ruamel.yaml read them like yamlkeep does.
DIFFERENT = {"JEF9/02", "L24T/01"}


def run(folder: Path) -> bool:
    data = (folder / "in.yaml").read_bytes()
    try:
        events = yamlkeep.loads(data)._text.events().decode()
    except yamlkeep.YamlSyntaxError:
        return (folder / "error").exists()
    return not (folder / "error").exists() and events == (folder / "test.event").read_text(encoding="utf-8")


def test_official_suite(corpus: Path) -> None:
    root = corpus / "yaml-test-suite"
    cases = sorted(p.parent for p in root.rglob("in.yaml"))
    assert len(cases) == 402
    failed = {c.relative_to(root).as_posix() for c in cases if not run(c)}
    assert failed == DIFFERENT


def test_nothing_changes_without_an_edit(corpus: Path) -> None:
    for p in (corpus / "yaml-test-suite").rglob("in.yaml"):
        data = p.read_bytes()
        try:
            file = yamlkeep.loads(data)
        except yamlkeep.YamlSyntaxError:
            continue
        assert file.to_bytes() == data
        assert not file.changed


if __name__ == "__main__":
    root = Path(__file__).parent / "corpus" / "yaml-test-suite"
    if not root.exists():
        pytest.exit("run `python tools/get_corpus.py` first")
    cases = sorted(p.parent for p in root.rglob("in.yaml"))
    failed = [c for c in cases if not run(c)]
    print(f"{len(cases) - len(failed)} of {len(cases)} cases pass")
    for c in failed:
        print(f"  fails: {c.relative_to(root)}  {(c / '===').read_text().strip()}")
