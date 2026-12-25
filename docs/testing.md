# Testing

What is tested, what came out of it on 25 December 2026, and how to run it yourself. All of it ran on Linux x86-64 with
Python 3.13 and Blood 0.0.22. [CONTRIBUTING.md](../CONTRIBUTING.md) explains how to build the engine first.

| What | Command | Result |
|---|---|---|
| Engine tests in Blood | `blood test core --release` | 24 of 24 |
| Python tests | `python -m pytest` | 322 pass, 1 is skipped for root |
| Official yaml-test-suite | `python tests/test_suite.py` | 400 of 402, [the other two](compatibility.md#the-official-test-suite) |
| Real files next to PyYAML and ruamel.yaml | `python tools/compare.py` | 1145 files, [all differences explained](compatibility.md#real-files-next-to-pyyaml-and-ruamelyaml) |
| Random and damaged input | `python tools/fuzz.py --minutes 62` | 29.7 million inputs in 62 minutes with two processes, and 1.2 million knots in 4 minutes: no failure |
| Tests of the tests | `python tools/mutate.py` | 50 of 50 broken engines are noticed |
| Built wheel in a new environment | see the `wheels` workflow | Python 3.10, 3.12 and 3.14 on Linux x86-64 |
| Types and style | `mypy`, `ruff check .`, `blood lint core cabi` | no findings |

## The four rules

yamlkeep promises: no edit, no change; nothing changes outside the edited place; the result holds exactly the asked data;
and an edit with two meanings is refused. Five kinds of tests check this:

- **Random files** (`tests/gen.py`, `tests/model.py`). A generator writes files with all styles, comments and line breaks.
  The same random edits go to yamlkeep and to plain Python data. Afterwards the data must be equal, all lines around the
  edit must be the same, and ruamel.yaml must read the same data from the result.
- **Random pieces** (`tests/soup.py`). Pieces of YAML in random order, such as `? `, `|2+`, `&x` and tabs. Most are not
  valid. Those that are get random edits.
- **Damaged files** (`tools/fuzz.py`). Bytes of random and real files are changed, deleted, doubled and inserted. Allowed
  are only a correct result or a documented error. A crash, a hang or an `EngineError` is a bug.
- **Random statements** (`tests/test_views.py`). The same statements, such as swaps, slices and `pop`, run on a yamlkeep
  file and on real dicts and lists.

- **Knots** (`tests/soup.py`). Anchors, aliases and merge keys that point into each other and into themselves, also as
  keys.

The long runs were worth it. Those before the last one found four bugs that all other tests had missed: a text that kept
a removed line break, missing quotes, a comment that was the end of a string, and a mapping with itself as a key, which
crashed the process.

Everything that ever failed is in `tests/past_cases.py` or has a test of its own in `tests/test_hard_cases.py`.

## Tests of the tests

`tools/mutate.py` breaks the engine on purpose in one place at a time: indentation is always 2, a comma stays behind, a
limit is gone, the final check says yes to everything. For each, at least one test must fail.

## What was not tested

- **macOS, Windows and Linux on ARM** were not tested by hand. GitHub Actions builds the wheels there and runs the Python
  tests with them. Windows is an experiment.
- Systems with musl, such as Alpine, have no wheels.
- Nobody outside the project has reviewed the code.
- The Blood compiler is young. A bug in it could be in the engine without any mistake in this repository. The final
  check after each edit would notice most of what such a bug could do to your data, but not all.
