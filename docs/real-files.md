# One changed value in real files

How many lines change when one value changes. Made by `python bench/real_files.py --write`.

| | Files with one changed line | Median | Average | Most |
|---|---|---|---|---|
| yamlkeep | 1071 of 1071 (100%) | 1 | 1.0 | 1 |
| ruamel.yaml, default settings | 167 of 1071 (16%) | 9 | 33.7 | 2923 |
| with `preserve_quotes=True`, `width=4096` | 258 of 1071 (24%) | 7 | 25.7 | 2092 |
| and with `indent(mapping=2, sequence=4, offset=2)` | 562 of 1071 (52%) | 1 | 71.8 | 13007 |

The 1071 files come from the repositories in [tools/get_corpus.py](../tools/get_corpus.py): Kubernetes, Helm, GitHub Actions, docker-compose, dbt, OpenAPI and Ansible. In each, the script picks one short text or whole number at random, but the same in every run. A number gets one more, and a text gets an `x` at its end.

For ruamel.yaml, the settings that fit one file do not fit the next one: the `indent()` of the last row is right for lists that are indented below their key, and wrong for those that are not.
