"""The four rules on random files and random edits. See model.py, gen.py and soup.py."""

from __future__ import annotations

from collections import Counter

import model
import soup

# Cases that failed once. They stay here for good.
PAST_FILES = [
    174,
    188,
    786,
    813,
    983,
    1051,
    1466,
    1975,
    2059,
    2243,
    2325,
    3265,
    3493,
    6364,
    7748,
    9417,
    11502,
    11641,
    12221,
    14847,
    15293,
    16437,
    17793,
    20968,
    24498,
    28880,
    29435,
    234313,
]
PAST_SOUPS = [
    2436,
    5891,
    9145,
    18051,
    33193,
    43319,
    57170,
    77060,
    80052,
    88125,
    92121,
    110542,
    126068,
    143457,
    150605,
    169194,
    181118,
    182536,
    199334,
    262079,
    266310,
    281132,
    289858,
    433163,
    447410,
    563640,
    735501,
    740976,
    1526479,
]


def test_random_files(seeds: int) -> None:
    total: Counter[str] = Counter()
    for seed in [*PAST_FILES, *range(seeds)]:
        total.update(model.check(seed))
    assert total["edits"] > seeds
    # The other parser must really have had a say.
    assert total["checked by ruamel.yaml"] > seeds


def test_strange_texts(seeds: int) -> None:
    did = Counter(soup.check(seed) for seed in [*PAST_SOUPS, *range(seeds * 10)])
    assert did["edited"] > seeds
    assert did["not YAML"] > seeds
