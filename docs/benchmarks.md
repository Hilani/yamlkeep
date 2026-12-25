# Benchmarks

Time to load a file, change one value and get the new text. Made by `python bench/bench.py --write`.

ruamel.yaml runs with `preserve_quotes=True` and `width=4096`, which changes the fewest lines.

| File | yamlkeep | ruamel.yaml | PyYAML with libyaml | Lines changed by yamlkeep | by ruamel.yaml | by PyYAML |
|---|---|---|---|---|---|---|
| 2 KB | 0.08 ms | 17 ms (221x) | 0.99 ms (13x) | 1 | 1 | 70 |
| 14 KB | 0.23 ms | 96 ms (418x) | 6.34 ms (28x) | 1 | 1 | 859 |
| 57 KB | 0.78 ms | 485 ms (624x) | 29 ms (38x) | 1 | 1 | 3449 |
| 364 KB | 5.23 ms | 3.1 s (584x) | 240 ms (46x) | 1 | 1 | 21799 |

The best of several runs. yamlkeep 0.1.0, ruamel.yaml 0.19.1, PyYAML 6.0.5, Python 3.13.18, Linux x86_64.

Changing 2180 values in the largest file at once took 66 ms.
