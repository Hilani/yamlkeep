# Contributing

The best bug report is a small YAML text, the edit, what came out, and what you expected. An `EngineError` is always a
bug, even when the file is strange. So is new text that does not look like the text around it.

## Build

You need Python 3.10 or newer and [Blood](https://github.com/anomalyco/blood) 0.0.22:

```sh
curl -fsSLO https://raw.githubusercontent.com/anomalyco/blood/v0.0.22/tools/install/install.sh
sh install.sh --version 0.0.22
export PATH="$HOME/.blood/bin:$PATH"

git clone https://github.com/Hilani/yamlkeep
cd yamlkeep
python -m venv .venv && . .venv/bin/activate
pip install ruff mypy pytest ruamel.yaml==0.19.1 PyYAML==6.0.5 types-PyYAML hatchling build
python tools/build.py          # builds the engine into python/yamlkeep
python tools/get_corpus.py     # downloads the test files, once
python -m pytest
```

`pip install .` builds and installs a wheel. It needs Blood on the path too.

## Where things are

| | |
|---|---|
| `core/` | The engine, in Blood. No file or network access. Start with `doc.blood` |
| `cabi/` | The C interface: handles and status codes, no decisions |
| `python/yamlkeep/` | The Python API, the command line, and everything that touches files |
| `tests/` | See [docs/testing.md](docs/testing.md) |
| `tools/`, `bench/` | Building, fuzzing, comparing, measuring |
| `docs/design.md` | The idea, the rules, and the decisions for hard cases. Read it first |

## Before a pull request

```sh
ruff check . && ruff format . && mypy
blood check && blood lint core cabi && blood test core --release
python tools/build.py && python -m pytest
python tools/fuzz.py --minutes 5 --seed 123
```

- A bug fix comes with a test that fails without it.
- Tell when an AI model wrote the change. That is fine; you answer for it like for your own code.
- The four rules in [docs/design.md](docs/design.md) are not for sale: no feature may weaken them.
- Numbers in the README and in `docs/` come from a script in this repository.

## Release

For maintainers. Once, before the first release:

1. Look again whether the name is free: https://pypi.org/project/yamlkeep/
2. On PyPI, under *Your projects → Publishing*, add a pending publisher: project `yamlkeep`, owner `Hilani`, repository
   `yamlkeep`, workflow `release.yml`, environment `pypi`. PyPI then trusts this workflow, and there is no password or
   token to lose.
3. On GitHub, under *Settings → Environments*, make an environment `pypi` and add yourself as a required reviewer. Then
   nothing is published without your click.

For every release:

1. Change `python/yamlkeep/_version.py` and `CHANGELOG.md`.
2. Wait until all checks of `main` are green.
3. `git tag v0.1.0 && git push origin v0.1.0`. The workflow builds and tests the wheels and asks for your approval.
