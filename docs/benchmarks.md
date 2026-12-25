# Benchmarks

Time to load a file, change one value and get the new text. Made by `python bench/bench.py --write`.

ruamel.yaml runs with `preserve_quotes=True` and `width=4096`, as its users do to keep quotes and long lines. The test file has the indentation that ruamel.yaml writes, so it also changes one line only. PyYAML cannot keep comments; it is here as a yardstick for speed.

| File | yamlkeep | ruamel.yaml | PyYAML with libyaml | Lines changed by yamlkeep | by ruamel.yaml | by PyYAML |
|---|---|---|---|---|---|---|
| 2 KB | 0.11 ms | 18 ms (163x) | 1.05 ms (9x) | 1 | 1 | 70 |
| 14 KB | 0.26 ms | 121 ms (464x) | 7.06 ms (27x) | 1 | 1 | 859 |
| 57 KB | 0.84 ms | 485 ms (574x) | 32 ms (38x) | 1 | 1 | 3449 |
| 364 KB | 5.19 ms | 3.6 s (685x) | 429 ms (83x) | 1 | 1 | 21799 |

The best of several runs. yamlkeep 0.1.0, ruamel.yaml 0.19.1, PyYAML 6.0.5, Python 3.13.18, Linux x86_64.

Changing 2180 values in the largest file at once took 101 ms.
