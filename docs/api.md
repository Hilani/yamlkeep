# Python API

Everything here can be imported from `yamlkeep`. The package is fully typed.

- [Loading](#loading) · [Paths](#paths) · [Reading](#reading) · [Changing](#changing) · [Comments](#comments)
- [Lists and mappings](#lists-and-mappings) · [Aliases and merge keys](#aliases-and-merge-keys) ·
  [Duplicate keys](#duplicate-keys) · [Saving](#saving) · [Errors](#errors) · [Threads](#threads)

## Loading

```python
import yamlkeep

file = yamlkeep.load("deployment.yaml")  # a path, or a file that is open in binary mode
file = yamlkeep.loads("a: 1  # one\n")  # text or UTF-8 bytes

assert file["a"] == 1
file["a"] = 2
assert file.text == "a: 2  # one\n"
```

Both take these options:

| Option | Default | Meaning |
|---|---|---|
| `duplicate_keys` | `"error"` | What a key means that is in a mapping twice: `"error"`, `"first"` or `"last"`. See [below](#duplicate-keys) |
| `max_bytes` | 64 MiB | The largest text. It can go up to 1 GiB |
| `max_depth` | 100 | How many collections can be inside each other. It can go up to 200 |
| `max_nodes` | 5 000 000 | How many values the text can hold |
| `max_alias_nodes` | 1 000 000 | How many values its aliases can stand for |

`dumps(value)` gives new YAML text for plain Python data, or the text of a loaded file.

### Several documents

A file with one document can be used like that document: it has `[]`, `in`, `len`, `get`, `keys`, `values` and `items`,
and `file.root` is the `Map` or `Seq` itself. With several, choose one:

```python
import yamlkeep

file = yamlkeep.load("deployment.yaml")
for document in file.documents:
    if document["kind"] == "Deployment":
        document["spec"]["replicas"] = 5
```

`file["kind"]` on such a file raises `AmbiguousError`. Documents cannot be added or removed in this version.

## Paths

Most methods take a path. It is a text such as `spec.containers[0].image`, or a tuple of keys and indexes:

```python
import yamlkeep

file = yamlkeep.loads("""\
metadata:
  annotations: {app.io/role: web}
ports: {80: http}
hosts: [a.example, b.example]
""")

assert file.at('metadata.annotations."app.io/role"') == "web"  # quotes for keys with dots or brackets
assert file.at(("metadata", "annotations", "app.io/role")) == "web"
assert file.at(("ports", 80)) == "http"  # keys that are not strings need a tuple
assert file.at("hosts[-1]") == "b.example"  # from the end, as in Python
```

The empty path `()` is the whole document. If a key comes from outside, use a tuple, so that a dot in it means nothing.

## Reading

| | Gives |
|---|---|
| `file["key"]`, `file.get("key", default)` | the value; `KeyError` (as `PathError`) when it is not there |
| `at(path)`, `at(path, default)` | the value at a path |
| `to_python()` | a plain copy of everything: dicts, lists, strings, numbers, booleans and None |
| `source(path)` | a single value as it is written, without quotes: `1.20` where the number is 1.2 |
| `tag(path)` | its tag, such as `!Ref`, or None |
| `lines(path)` | its first and last line, from 1 |
| `file.text`, `file.to_bytes()` | the text with all edits |
| `file.changed`, `file.diff()` | whether something changed, and what, as a unified diff |

These work on a file, a document, and on every mapping and list in it.

Types follow YAML 1.2, so `yes`, `no`, `on` and `off` are strings, `0755` is the number 755, and dates are strings.
[Compatibility](compatibility.md) compares this with PyYAML and ruamel.yaml.

## Changing

```python
import yamlkeep

file = yamlkeep.load("values.yaml")

file.set("image.tag", "1.30")  # or file["image"]["tag"] = "1.30"
file.set("resources.limits.cpu", 2, create=True)  # adds what is missing on the way
file.append("ingress.hosts", "shop.example.org")
file.insert_at("env", 0, {"name": "TZ", "value": "UTC"})
file.insert_key("image", "digest", "sha256:0000", after="tag")
file.rename("replicaCount", "replicas")
file.delete("ingress.enabled")
```

| | |
|---|---|
| `set(path, value, shared=None, create=False)` | Sets a value. Gives True when the text changed. Without `create`, only the last key of the path may be new |
| `append(path, value)`, `insert_at(path, index, value)` | Add an item to a list |
| `insert_key(path, key, value, before=None, after=None)` | Adds a key next to another one. `mapping["key"] = value` adds it at the end |
| `rename(path, key)` | Gives a key another name. It stays in its place |
| `delete(path, comments=False)` | Deletes a key or an item. `comments=True` also deletes the comment lines directly above it |

Values can be strings, numbers, booleans, None, and dicts, lists and tuples of them. Dates and other objects raise
`TypeError`: turn them into strings first.

They can also be a `Map` or `Seq` from a yamlkeep file. The copy keeps the way its values are written (`0755`, `yes`,
`3.10`), but not its comments. If a tag such as `!Ref` would be lost, the edit is refused; `to_python()` copies the plain
data.

**What is equal stays.** Setting `1.1` where the file says `1.10` changes nothing. Setting a dict over a dict or a list
over a list changes only what is different, so comments and quotes between the changes stay. Items of a list are matched
by what is in them, first of all by their `id`, `name` or `key`. The order of keys does not count as a difference, and
items that change their order are written anew:

```python
import yamlkeep

file = yamlkeep.loads("""\
hosts:
  - a.example    # the old one
  # - test.example
  - b.example
""")
file["hosts"] = ["a.example", "b.example", "c.example"]
assert (
    file.text
    == """\
hosts:
  - a.example    # the old one
  # - test.example
  - b.example
  - c.example
"""
)
```

**Empty lines follow the text around them.** If all entries of a list or mapping are separated by empty lines, a new one is
too. Deleting an entry does not leave two gaps where one was.

**Every edit is checked.** The result is parsed again and compared with the old text before the edit counts. When an
edit fails, nothing has changed.

## Comments

```python
import yamlkeep

file = yamlkeep.loads("# Ask Mira first\nreplicas: 3  # two were not enough\n")

assert file.comment("replicas") == "two were not enough"
assert file.comment("replicas", above=True) == "Ask Mira first"

file.set_comment("replicas", "for the sale")
file.set_comment("replicas", None, above=True)
assert file.text == "replicas: 3  # for the sale\n"
```

## Lists and mappings

`file["env"]` gives a `Seq` and `file["image"]` a `Map`. They are used like a `list` and a `dict` (Python's
`MutableSequence` and `MutableMapping`), and each change goes into the text at once. What makes a new list or dict, such
as `sort`, `copy`, `+` and `|`, is not there: use `to_python()` or `sorted()` and assign the result. They also have the methods with paths from above, relative to themselves:

```python
import yamlkeep

file = yamlkeep.load("values.yaml")
for item in file["env"]:
    if item["name"] == "MODE":
        item["value"] = "test"
        item.set_comment("value", "only this week")
file["env"].extend([{"name": "A", "value": "1"}, {"name": "B", "value": "2"}])
```

They follow their value when other edits move it. When it is deleted or replaced, using them raises `StaleError`. Only
one thing is still possible then: to put the old value in another place. So `a[0], a[1] = a[1], a[0]` works.
They are equal to plain dicts and lists with the same data. `to_python()` makes a copy that has nothing to do with the
file any more, which is also much faster for reading large files.

## Aliases and merge keys

A value that comes through an alias (`*name`) or a merge key (`<<`) is in several places at once. yamlkeep reads it, but
does not guess what a change of it means:

```python
import yamlkeep

file = yamlkeep.load("compose.yaml")
assert file.at("services.web.restart") == "always"  # comes from <<: *app

try:
    file.set("services.web.restart", "no")
except yamlkeep.AmbiguousError as error:
    print(error)

file.set("services.web.restart", "no", shared="here")  # a key of its own in `web`
file.set("services.worker.image", "shop:1.26", shared="everywhere")  # changes it in &app
```

A change at the anchor itself (`file.set("x-app.image", ...)`) needs no choice: that is what an anchor is for.

## Duplicate keys

YAML forbids a key that is in a mapping twice, but such files exist, and programs read them differently. yamlkeep loads
them, and lets you change everything else. Reading or changing that key raises `AmbiguousError`, and so does
`to_python()`. With `duplicate_keys="last"` you get what most programs do, and `"first"` is there too. Then an edit
changes the one that counts, and `delete` deletes all of them.

## Saving

```python
import yamlkeep

file = yamlkeep.load("values.yaml")
file["replicaCount"] = 5
file.save()  # to the same file; gives False when nothing changed
file.save("other.yaml")  # to another file
```

- The new text goes to a temporary file in the same folder, is flushed to the disk, and then replaces the old file in
  one step. A crash leaves either the old or the new file, never a half one.
- `FileChangedError` when somebody else changed the file after it was loaded. Load it again. Programs that use yamlkeep
  wait for each other while they save, so none of them undoes the edit of another. A program that does not could still
  write in the very short time between this comparison and the replacing.
- Permissions stay. The owner, the group and extended attributes stay when the system allows it.
- A symbolic link stays a link, and the file it points to is replaced.
- A file with several hard links is refused, because its other names would keep the old text. `break_hard_links=True`
  saves it anyway.
- A file without any right to write is refused, also for root. So is a file that is mounted on its own, as with
  `docker run -v ./a.yaml:/a.yaml`, because no other file can take its place: mount the folder.

## Errors

All are subclasses of `YamlKeepError` and have `line` and `column`, which are None when no place is to blame.

| | |
|---|---|
| `YamlSyntaxError` (also a `ValueError`) | The text is not valid YAML, or not UTF-8 |
| `LimitError` (also a `ValueError`) | A limit was reached |
| `PathError` (also a `LookupError`) | There is nothing at the path. `file["key"]` raises one that is also a `KeyError`, and lists one that is also an `IndexError` |
| `AmbiguousError` (also a `ValueError`) | The edit has more than one meaning: aliases, merge keys, duplicate keys, several documents |
| `UnsupportedError` (also a `ValueError`) | A valid wish that yamlkeep does not do |
| `EditError` (also a `ValueError`) | The edit makes no sense for this value, such as adding to a list that is none |
| `StaleError` | The value behind a `Map` or `Seq` is gone |
| `SaveError`, `FileChangedError` (also an `OSError`) | The file was not saved, and is as it was |
| `EngineError` (also a `RuntimeError`) | A bug in yamlkeep that stopped itself in time. Please report it |

## Threads

Different files can be used in different threads without a thought. Edits of one file from several threads wait for each
other, but if one of them deletes what another one wants to change, the second gets an error. A thread needs a stack of
at least 512 KiB, which only matters when you make it smaller with `threading.stack_size`.
