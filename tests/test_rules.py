"""The four rules on random files and random edits. See model.py, gen.py and soup.py."""

from __future__ import annotations

from collections import Counter

import pytest

import model
import soup
import yamlkeep
from past_cases import CASES


def test_random_files(seeds: int) -> None:
    total: Counter[str] = Counter()
    for seed in range(seeds):
        total.update(model.check(seed))
    assert total["edits"] > seeds
    # The other parser must really have had a say.
    assert total["checked by ruamel.yaml"] > seeds


def test_strange_texts(seeds: int) -> None:
    did = Counter(soup.check(seed) for seed in range(seeds * 10))
    assert did["edited"] > seeds
    assert did["not YAML"] > seeds


@pytest.mark.parametrize("case", range(len(CASES)))
def test_what_once_went_wrong(case: int) -> None:
    text, edits = CASES[case]
    try:
        file = yamlkeep.loads(text)
    except yamlkeep.YamlKeepError:
        assert not edits
        return
    assert file.to_bytes() == (text.encode() if isinstance(text, str) else text)
    for n, method, args, options in edits:
        before = file.to_bytes()
        try:
            getattr(file if n is None else file.documents[n], method)(*args, **options)
        except yamlkeep.EngineError:
            raise
        except yamlkeep.YamlKeepError:
            assert file.to_bytes() == before
        assert yamlkeep.loads(file.to_bytes())._text.events() == file._text.events()
