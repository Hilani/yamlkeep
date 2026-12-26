<p align="center">
  <img src="docs/images/banner.png" alt="yamlkeep: change one value, get a one-line diff. Comments, quotes and spacing stay byte for byte the same." width="100%">
</p>

# yamlkeep

**Change one value in a YAML file and get a one-line diff.** Every comment, quote, space and line break that you did
not touch stays as it was, byte for byte. A Python package and a command line tool.

```console
$ yamlkeep set spec.replicas 5 deployment.yaml --where kind=Deployment --dry-run
```

![The same edit, replicas 3 to 5, in the same file: yamlkeep changes one line, ruamel.yaml with default settings changes 17 lines.](docs/images/diff.png)

<details>
<summary>Both diffs as text</summary>

yamlkeep:

```diff
-  replicas: 3        # two were not enough in December
+  replicas: 5        # two were not enough in December
```

ruamel.yaml with default settings, for [this file](examples/deployment.yaml):

```diff
-  labels: {app: shop, tier: "front"}
+  labels: {app: shop, tier: front}
-  replicas: 3        # two were not enough in December
+  replicas: 5        # two were not enough in December
-        - name: shop
-          image: "registry.example.com/shop:1.25"
-          args: ["--port", "8080"]
-          env:
-            - name: MODE
-              value: 'production'    # not "prod"
-            - name: CACHE_SIZE
-              value: "1000"
-          command:
-            - /bin/sh
-            - -c
-            - |
-              exec shop serve
+      - name: shop
+        image: registry.example.com/shop:1.25
+        args: [--port, '8080']
+        env:
+        - name: MODE
+          value: production          # not "prod"
+        - name: CACHE_SIZE
+          value: '1000'
+        command:
+        - /bin/sh
+        - -c
+        - |
+          exec shop serve
-    - port: 80
-      targetPort: 8080
+  - port: 80
+    targetPort: 8080
```

</details>

ruamel.yaml has settings that help. Here is one changed value in each of 1071 real files from Kubernetes, Helm, GitHub
Actions, docker-compose, dbt, OpenAPI and Ansible repositories:

| | Files with one changed line | Median | Average |
|---|---|---|---|
| **yamlkeep** | **1071 of 1071 (100%)** | **1** | **1.0** |
| ruamel.yaml, default settings | 167 of 1071 (16%) | 9 | 33.7 |
| with `preserve_quotes=True`, `width=4096` | 258 of 1071 (24%) | 7 | 25.7 |
| and with `indent(mapping=2, sequence=4, offset=2)` | 562 of 1071 (52%) | 1 | 71.8 |

The settings that fit one file do not fit the next one. yamlkeep has nothing to set. `python bench/real_files.py` counts
again, and `python bench/diff.py values.yaml image.tag 1.30` compares both on a file of yours.

> [!WARNING]
> This is version 0.1. The engine is written in [Blood](https://github.com/anomalyco/blood), a young language that is
> itself pre-alpha. Read [Is it safe?](#is-it-safe) before you rely on it.

## Install

```sh
pip install yamlkeep
```

Python 3.10 or newer, no other packages. The wheels hold a ready-built engine for:

- Linux with glibc 2.34 or newer (Ubuntu 22.04, Debian 12, RHEL 9), on x86-64 and arm64
- macOS 15 or newer on Apple silicon
- Windows on x86-64, as an experiment

You need Blood only to [build it from source](CONTRIBUTING.md#build).

## Python

```python
import yamlkeep

file = yamlkeep.load("values.yaml")

file["replicaCount"] = 5
file["image"]["tag"] = "1.30"  # stays in quotes, or it would be the number 1.3
file["env"].append({"name": "REGION", "value": "eu-north-1"})  # indented like its neighbours
del file["image"]["pullPolicy"]

print(file.diff())
file.save()
```

`file["env"]` works like a list and `file["image"]` like a dict. Single values are plain strings, numbers, booleans
and None. Long paths have a short form, and you can also change plain data and assign it back:

```python
import yamlkeep

file = yamlkeep.load("values.yaml")

file.at("env[0].name")  # 'MODE'
file.set("resources.limits.cpu", 2, create=True)
file.rename("ingress.hosts", "domains")
file.set_comment("replicaCount", "Black Friday")

data = file.to_python()
data["ingress"]["domains"].append("shop.example.org")
file.root = data  # writes only the difference
```

A file with several documents has them in `file.documents`. The [API page](docs/api.md) has everything.

## Command line

```sh
yamlkeep get image.tag values.yaml
yamlkeep set image.tag 1.30 values.yaml               # a string stays a string
yamlkeep set spec.replicas 5 'k8s/**/*.yaml' --where kind=Deployment
yamlkeep append ingress.hosts shop.example.org values.yaml
yamlkeep delete ingress values.yaml --dry-run         # shows the diff, writes nothing
yamlkeep set replicaCount 5 values.yaml --check       # for CI: status 1 if it is not 5
```

`set` changes what is there. A path with a typing mistake is an error, not a new key, unless you say `--create`.
With many files, nothing is written when one of them fails. The [command line page](docs/cli.md) lists all options and
exit codes.

![A terminal: yamlkeep sets a value, appends to a list, reads it back, refuses an edit that has two meanings, and shows a diff after the user chose one.](docs/images/terminal.png)

## How it works

yamlkeep never writes a file back from a parsed tree. It keeps the original bytes, finds out where every value stands,
and replaces only the bytes of the edit. Then it parses the result again and compares: **if anything but the asked
change is different, the edit is refused** and the text stays as it was. The [design page](docs/design.md) explains
the hard cases.

New text follows the text around it: indentation, dashes, quotes, brackets, line breaks. Strings that another program
would take for something else (`no`, `1.10`, `012`, `2001-12-14`, `~`) get quotes. When an edit has two meanings (a key
that is there twice, a value that comes through an alias), yamlkeep says so instead of guessing.

## Speed

Load a file, change one value, get the new text:

| File | yamlkeep | ruamel.yaml |
|---|---|---|
| 2 KB | 0.09 ms | 14 ms |
| 14 KB | 0.22 ms | 91 ms |
| 57 KB | 0.66 ms | 369 ms |
| 364 KB | 4.01 ms | 2.5 s |

Python 3.13 on Linux x86-64. Run `python bench/bench.py` for your machine; [more numbers](docs/benchmarks.md).

## Is it safe?

What is tested, and how to run it yourself, is on the [testing page](docs/testing.md). In short:

- 400 of the 402 cases of the official yaml-test-suite pass. The other two are about a missing line break at the end of
  a file; there yamlkeep reads what PyYAML, libyaml and ruamel.yaml read.
- 1145 real files (Kubernetes, Helm, GitHub Actions, docker-compose, dbt, OpenAPI, Ansible) give the same data as
  PyYAML and ruamel.yaml, except for [known differences](docs/compatibility.md) between YAML 1.1 and 1.2.
- Random files get random edits, and ruamel.yaml must read the expected data from the result. The last hour of this and of
  damaged files had 29.7 million inputs and no failure.
- The tests notice when the engine is broken on purpose: 50 of 50 times.

And what you should know:

- Blood is pre-alpha. Its ownership checker still accepts some unsafe programs, and its cryptography is unaudited.
  yamlkeep uses no cryptography, except a hash function that protects its tables against prepared keys.
- The engine cannot open files, use the network or start programs: its package asks for no such rights, and the
  compiler refuses the code otherwise. Python opens and saves the files.
- Tags never build objects, and [limits](SECURITY.md#limits) stop files that are too deep, too large, or full of aliases.
- Saving replaces the file in one step, keeps its rights, and refuses when the file changed after it was loaded.
- Only Linux x86-64 was tested by hand. The other systems are tested by GitHub Actions.
- Nobody outside the project has reviewed the code yet. That is why every edit is checked, and why the tests are as they are.

## Coming from ruamel.yaml

| ruamel.yaml | yamlkeep |
|---|---|
| `YAML().load(path)` | `yamlkeep.load(path)` |
| `yaml.dump(data, file)` | `file.save()` |
| `yaml.load_all(...)` | `file.documents` |
| `data["a"]["b"] = 1` | the same |
| `data.insert(0, "key", value)` | `file.insert_key((), "key", value, before="first")` |
| `data.yaml_add_eol_comment("text", "key")` | `file.set_comment("key", "text")` |
| `data.yaml_set_comment_before_after_key("key", before="text")` | `file.set_comment("key", "text", above=True)` |
| `yaml.preserve_quotes`, `yaml.width`, `yaml.indent(...)` | not needed |
| dates become `datetime` | dates stay strings |
| own classes with tags | not supported; tags stay in the file and `file.tag(path)` gives them |

yamlkeep is not a drop-in replacement. If you build YAML from Python objects, need your own tags, or need full YAML 1.1,
ruamel.yaml is the better tool.

## Other tools

[yq](https://github.com/mikefarah/yq) is far better at queries, and reads JSON, XML and more. It writes the file again;
its README says that it keeps comments and white space as much as possible, but not in all cases. These share the idea of
keeping your bytes, and may fit you better:

- [yqr](https://github.com/zoosky/yqr): a command line tool in Rust with jq-like queries.
- [edikt](https://github.com/jhheider/edikt): a command line tool and Rust crates, also for JSON5, TOML and other formats.
- [noyalib](https://github.com/sebastienrousseau/noyalib): a Rust library with serde support and lossless editing.
- [yamlium](https://github.com/erikmunkby/yamlium): a parser in pure Python with structured access to comments.

## Contributing

Bug reports with a small YAML text are the most welcome thing. See [CONTRIBUTING.md](CONTRIBUTING.md), and
[SECURITY.md](SECURITY.md) for problems that should not be public.

[MIT](LICENSE). [THIRD_PARTY.md](THIRD_PARTY.md) lists what comes from others, among them the way Python talks to the
engine, which is adapted from [bpypdf](https://github.com/qnoox/bpypdf).
