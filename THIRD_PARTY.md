# Third-party material

yamlkeep's own code is under the MIT licence in [LICENSE](LICENSE). It contains the following material by others.

## bpypdf

The way the Python side talks to the engine (`cabi/abi.blood`, `python/yamlkeep/_engine.py`) and the build scripts
(`tools/build.py`, `tools/hatch_build.py`) are adapted from [bpypdf](https://github.com/qnoox/bpypdf), BSD-3-Clause.
See [licenses/bpypdf-LICENSE.txt](licenses/bpypdf-LICENSE.txt).

## Blood

The compiled engine contains parts of the standard library and runtime of [Blood](https://github.com/anomalyco/blood),
MIT. See [licenses/blood-LICENSE.txt](licenses/blood-LICENSE.txt), its own notices in
[licenses/blood-THIRD-PARTY-NOTICES.md](licenses/blood-THIRD-PARTY-NOTICES.md), and
[licenses/UNICODE-LICENSE.txt](licenses/UNICODE-LICENSE.txt).

## Used only for testing, and not part of the package

`tools/get_corpus.py` downloads these at fixed commits. None of their files are in this repository.

| Source | Licence |
|---|---|
| [yaml/yaml-test-suite](https://github.com/yaml/yaml-test-suite) | MIT |
| [kubernetes/examples](https://github.com/kubernetes/examples) | Apache-2.0 |
| [prometheus-community/helm-charts](https://github.com/prometheus-community/helm-charts) | Apache-2.0 |
| [actions/starter-workflows](https://github.com/actions/starter-workflows) | MIT |
| [docker/awesome-compose](https://github.com/docker/awesome-compose) | CC0-1.0 |
| [dbt-labs/dbt-utils](https://github.com/dbt-labs/dbt-utils) | Apache-2.0 |
| [OAI/learn.openapis.org](https://github.com/OAI/learn.openapis.org) | CC-BY-4.0 |
| [geerlingguy/ansible-for-devops](https://github.com/geerlingguy/ansible-for-devops) | MIT |

The tests also use Blood's `yaml` and `verify` packages (MIT), PyYAML (MIT) and ruamel.yaml (MIT).
