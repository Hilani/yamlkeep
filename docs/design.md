# Design

## The idea

yamlkeep never writes a file back from a parsed tree. It keeps the original bytes, parses them into a
tree that knows the exact byte position of everything, and turns each edit into a few small splices:
"replace bytes 120 to 121 with `5`". Bytes that no splice names are copied, so they cannot change.

```
text ──parse──▶ tree with byte positions ──plan──▶ splices ──apply──▶ new text ──parse──▶ new tree
                      │                                                                      │
                      └───────────────── compare: is only the asked change different? ───────┘
                                              yes: accept     no: refuse, keep the old text
```

## The four rules

1. No edits: output equals input, byte for byte.
2. After edits: every byte outside the edited places is unchanged.
3. After edits: parsing the output gives exactly the data you get by making the same change to the
   parsed input. The engine checks this after **every** edit, before it accepts it.
4. When an edit has two meanings, it is refused with an explanation, unless the caller chose one.

Rule 3 is checked by code that shares nothing with the code that plans the edit: `verify.blood` walks
the old and the new tree side by side and knows only what the edit *means*. It also refuses new text
without quotes that a YAML 1.1 reader would take for a number or a date.

## Layers

| Part | Language | May do |
|---|---|---|
| `core/` | Blood, `caps: []`, no `ffi` | parse, read, plan, verify. The compiler refuses file, network, process, clock and raw-pointer access |
| `cabi/` | Blood, `caps: []`, `ffi` | 64-bit handles in, status codes out. Decides nothing |
| `python/yamlkeep` | Python, no dependencies | opens and saves files, the Python API, the command line |

A handle is checked on every use. A trap in the engine (a bug that stopped itself) becomes a Python
exception, and that document is closed.

## Hard cases, and what happens

| Case | Decision |
|---|---|
| The new value equals the old one | Nothing changes, not even `1.10` to `1.1` |
| String that another reader would take for something else (`no`, `012`, `1.10`, `1e3`, `~`, dates) | Quoted, in the quote style the file uses. Checked against YAML 1.1 and 1.2 |
| Setting a dict over a dict, or a list over a list | Only the differences are edited, so comments between unchanged items stay. Every value gets a 64-bit SipHash fingerprint; equal items are found with a longest common subsequence, and changed ones by `id`, `name`, `key` or most equal parts |
| Block scalar | Header, indentation and comment stay. The chomping sign follows the new text |
| A long folded or quoted string | Only the changed words are replaced, and the lines stay. When that is not possible, the string is written anew |
| New string with several lines | A `|` block, unless it is inside brackets or a block cannot hold it |
| A value inside a flow collection (`{a: 1}`) | Written in flow style, with commas in the right place |
| New item | Indentation, dash offset, quotes and line ending come from its neighbours, then from the whole file |
| Deleting the only item of a block collection | The collection becomes `{}` or `[]`, because an empty value would mean null |
| Comment directly above a deleted item | Stays by default (`comments=True` takes it too). Losing text is worse than leaving it |
| Empty lines | A new entry gets one when all its neighbours have one. A deleted entry takes one with it when two would be left |
| Duplicate keys | The file loads. Reading or editing *that* key is refused, unless the caller chose `first` or `last`. Then deleting it deletes all of them |
| A value reached through an alias or a merge key | Editing is refused, unless the caller says `shared="here"` or `shared="everywhere"` |
| Deleting a key that hides a merged one | Refused, unless the caller says `shared="here"`, because the merged value would show up |
| Deleting an anchor that is still used | Refused |
| `yes` and `no` in a file for a YAML 1.1 reader | `yes` without quotes becomes `no` without quotes, because quotes would turn a boolean of that reader into a string |
| Editing a value that carries an anchor | Allowed: that is what the anchor is for. Every alias follows |
| Tags | Never build objects. A tag stays when the new value is of the same kind |
| Closing `]` or `}` that is not indented | Accepted, like PyYAML, libyaml and go-yaml, although YAML 1.2.2 forbids it |
| Tabs as indentation, undefined aliases, bad escapes | Refused with line and column |

## Limits

Input size, depth, node count and alias expansion have limits (see [SECURITY.md](../SECURITY.md)).
Hash tables that hold keys from the file are seeded with random bytes from Python.

## Saving

Python takes a lock on the folder (`flock`, where the system has it), so that programs which use
yamlkeep save one after the other. It writes a temporary file in the same folder, copies mode and
owner, and flushes it to disk. Then it reads the original again, refuses if it changed since it was
loaded, and replaces it in one step. A symbolic link stays a link and its target is replaced. A file with several hard links is
refused by default, because a replaced file would silently separate from the other names.

## Values that point into a file

`file["spec"]` is not a copy. It holds a path and follows a list of the edits that were made since: an item that was
inserted in front of it moves its index, a renamed key changes its path. When its value was deleted or replaced, it says
so instead of showing something else.
