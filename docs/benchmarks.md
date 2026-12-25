# Benchmarks

Time to load a file, change one value and get the new text. Made by `python bench/bench.py --write`.

ruamel.yaml runs with `preserve_quotes=True` and `width=4096`, as its users do to keep quotes and long lines. The test file has the indentation that ruamel.yaml writes, so it also changes one line only. PyYAML cannot keep comments; it is here as a yardstick for speed.

| File | yamlkeep | ruamel.yaml | PyYAML with libyaml | Lines changed by yamlkeep | by ruamel.yaml | by PyYAML |
|---|---|---|---|---|---|---|
| 2 KB | 0.09 ms | 17 ms (200x) | 1.02 ms (12x) | 1 | 1 | 70 |
| 14 KB | 0.23 ms | 116 ms (505x) | 7.13 ms (31x) | 1 | 1 | 859 |
| 57 KB | 0.77 ms | 503 ms (652x) | 27 ms (36x) | 1 | 1 | 3449 |
| 364 KB | 4.70 ms | 3.0 s (645x) | 219 ms (46x) | 1 | 1 | 21799 |

The best of several runs. yamlkeep 0.1.0, ruamel.yaml 0.19.1, PyYAML 6.0.5, Python 3.13.18, Linux x86_64.

Changing 2180 values in the largest file at once took 65 ms.
