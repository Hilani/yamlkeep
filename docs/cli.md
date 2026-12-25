# Command line

```
yamlkeep get    PATH FILE...
yamlkeep set    PATH VALUE FILE...
yamlkeep append PATH VALUE FILE...
yamlkeep delete PATH FILE...
```

A path looks like `spec.containers[0].image`. Keys with dots or brackets need quotes: `'metadata.labels."app.io/name"'`.
A lone dot is the whole document.

`FILE` can be a pattern. Put it in quotes, so that yamlkeep and not your shell looks for the files, and `**` finds
folders in folders. `-` reads standard input and writes to standard output.

## Values

`set` looks at what is there. **A string stays a string**, whatever the new text looks like. In other places, a single
word is read as YAML, so `5` is a number and `true` a boolean, and all other text is a string. Lists and mappings need
`--yaml`.

```sh
yamlkeep set image.tag 1.30 values.yaml                          # tag: "1.30", because it was a string
yamlkeep set replicaCount 5 values.yaml                          # replicaCount: 5
yamlkeep set replicaCount 5 values.yaml --string                 # replicaCount: "5"
yamlkeep set resources '{limits: {cpu: 2}}' values.yaml --yaml   # YAML or JSON on one line
yamlkeep set resources.limits.memory 2Gi values.yaml --create    # adds what is missing
```

Without `--create`, a path that is not there is an error. A typing mistake never becomes a new key.

`--yaml` keeps numbers as you typed them (`1.50` stays `1.50`).

Put `--` in front of a value that starts with a dash:

```sh
yamlkeep set replicaCount -- -1 values.yaml
```

## Several documents

A file with several documents needs one of these:

```sh
yamlkeep set spec.replicas 5 deployment.yaml --where kind=Deployment
yamlkeep set spec.replicas 5 deployment.yaml --where kind=Deployment --where metadata.name=shop
yamlkeep get kind deployment.yaml --doc 1
yamlkeep get kind deployment.yaml --all-docs
```

`--where` compares the value as it is written, without quotes. It also chooses among files: files without such a document
are left out.

## Many files

```sh
yamlkeep set spec.replicas 5 'k8s/**/*.yaml' --where kind=Deployment
```

All files are read, edited and checked first. When one of them fails, **none** is written.

## Options for changes

| | |
|---|---|
| `-n`, `--dry-run` | Prints a diff and writes nothing |
| `--check` | Writes nothing. Status 1 when a file is not as asked, for CI |
| `--shared here`, `--shared everywhere` | For a value that comes through an alias or a merge key. Without it, the edit is refused. See [the API page](api.md#aliases-and-merge-keys) |
| `--duplicates first`, `--duplicates last` | Which one counts when a key is there twice. Without it, that key is refused |
| `--break-hard-links` | Also saves files that have several hard links |
| `--max-bytes N` | Largest file to read; the default is 64 MiB |
| `append --unique` | Does nothing when the list already has this item |
| `delete --with-comments` | Also deletes the comment lines directly above it |
| `delete --missing-ok` | It is fine when the path is not there |

## get

Strings are printed without quotes, and numbers with the digits of the file, so `1.20` is not turned into 1.2. Mappings
and lists are printed as JSON, and `--json` does the same with single values. `--default TEXT` is printed when the path
is not there.

```sh
yamlkeep get image.tag values.yaml
yamlkeep get ingress values.yaml
yamlkeep get image.digest values.yaml --default none
```

## Exit status

| | |
|---|---|
| 0 | Done, or nothing to do |
| 1 | `--check`: at least one file is not as asked |
| 2 | Wrong usage |
| 3 | The path is not there |
| 4 | Refused, because the edit has more than one meaning or is not supported |
| 5 | A file is not valid YAML, or a limit was reached |
| 6 | A file cannot be read or written |
| 70 | A bug in yamlkeep that stopped itself in time |

With several files, the status is that of the first problem. Messages go to standard error. Control characters from a
file are shown as `\x1b` and never reach your terminal in a message or a diff; `get` prints them only when its output is
not a terminal.
