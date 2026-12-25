# Compatibility

yamlkeep reads YAML 1.2 with the core schema. This page says where it reads something else than other programs, and how
that was measured.

## The official test suite

`python tests/test_suite.py` runs all 402 cases of the [yaml-test-suite](https://github.com/yaml/yaml-test-suite),
release 2022-01-17. **400 pass.** These two do not:

| Case | What is in it | The suite wants | yamlkeep, PyYAML, libyaml and ruamel.yaml read |
|---|---|---|---|
| JEF9/02 | `- \|+` and then a line of spaces without a line break at the end | `"\n"` | `""` |
| L24T/01 | `foo: \|`, `  x` and then a line of three spaces without a line break at the end | `"x\n \n"` | `"x\n "` |

yamlkeep is less strict than YAML 1.2 in one point that no case of the suite tests: a closing `]` or `}` may stand in
the column of its key, because many real files do that and most readers accept it.

## Real files, next to PyYAML and ruamel.yaml

`python tools/get_corpus.py` downloads YAML files from seven repositories with free licences (Kubernetes examples, Helm
charts, GitHub Actions, docker-compose, dbt, OpenAPI and Ansible), each at a fixed commit. `python tools/compare.py`
reads them with all three libraries. These are **1145 files with 6.6 MB**; Helm templates are left out, because they are
only YAML after they are filled in.

| | The same data | Differences | Read by neither | Only yamlkeep reads it | Only the other reads it |
|---|---|---|---|---|---|
| ruamel.yaml | 1130 | 1 | 13 | 1 | 0 |
| PyYAML | 897 | 235 | 8 | 0 | 5 |

Every difference has one of these reasons:

| Text | yamlkeep and YAML 1.2 | PyYAML and YAML 1.1 | ruamel.yaml |
|---|---|---|---|
| `yes`, `no`, `on`, `off`, as a value or as a key (`on:` in GitHub Actions) | string | boolean | string |
| `0755` | the number 755 | octal, 493 | the number 755 |
| `2001-12-14` | string | `datetime.date` | `datetime.date` |
| a key that is in a mapping twice | refused, unless you choose | the last one wins | refused |
| `=` as a value | string | refused | refused |

The numbers count files, and one file can have several of these.

## What yamlkeep writes

Files are often read by programs that follow YAML 1.1. So yamlkeep puts a string in quotes when **either** version would
read something else without them: `yes`, `no`, `on`, `off`, `012`, `1.10`, `1e3`, `1_000`, `12:30:45`, `2001-12-14`, `~`,
`null`, and text with `: ` or ` #`. Numbers like `1e+16` get a dot, because YAML 1.1 needs one.

It changes nothing about what is in the file already. If a file says `mode: 0644`, it stays that way, and `yes` is only
replaced by `no`, without quotes, when it had none before.
