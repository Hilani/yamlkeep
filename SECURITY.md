# Security

## Reporting a problem

Please do not open a public issue for a security problem. Use **Security → Report a vulnerability** in this repository
on GitHub, which only the maintainers can read. A small YAML text that shows the problem helps most.

Security problems are, for example: a file that crashes or hangs the process, reads or writes memory it should not, gets
past a limit, controls the terminal, or makes yamlkeep save something else than you asked for.

Only the newest version gets fixes.

## What protects you

- **No code from files.** Tags never build objects. There is no unsafe mode.
- **The engine cannot reach your system.** The package that parses and edits has no right to files, network, processes,
  the clock or raw memory (`caps: []` and no `ffi` in [core/package.blood](core/package.blood)), and the Blood compiler
  refuses to build it otherwise. A thin layer in `cabi/` passes bytes in and out. Only Python opens and writes files.
- **Limits**, see below.
- **Every edit is checked.** The new text is parsed again, and compared with the old one by code that does not know how
  the edit was made. If anything but the asked change is different, the edit is refused.
- **Saving in one step.** The new text goes to a new file with a random name in the same folder, which nobody else can
  read before it has the permissions of the original. It is flushed to the disk and then replaces the original. If the
  original changed since it was loaded, the save is refused. Programs that use yamlkeep take a lock while they save. Any
  other program could still write in the very short time between the comparison and the replacing.
- **Terminals.** Control characters from a file are escaped in messages and diffs.
- **Prepared keys.** Hash tables are seeded with random bytes, so a file cannot make them slow on purpose.

## Limits

| | Default | Highest | Option |
|---|---|---|---|
| Size of a text | 64 MiB | 1 GiB | `max_bytes`, `--max-bytes` |
| Collections inside each other | 100 | 200 | `max_depth` |
| Values in a text | 5 000 000 | about 4 000 000 000 | `max_nodes` |
| Values that aliases stand for | 1 000 000 | none | `max_alias_nodes` |

A text at the default limits can need more than a gigabyte of memory. Lower `max_bytes` when strangers send you files.

## Links

- A symbolic link stays a link, and the file that it points to is replaced. In a folder where others can write, somebody
  could put a link in place of your file, as with every program that follows links.
- A file with several hard links is refused, unless you allow it: replacing it would separate it from its other names.

## What you should know

- The engine is written in [Blood](https://github.com/anomalyco/blood) 0.0.22, which is pre-alpha. Its ownership checker
  still accepts some unsafe programs, so its promise of memory safety is not complete, and its cryptography is
  unaudited. yamlkeep uses no cryptography, except SipHash for its hash tables.
- Nobody outside this project has reviewed the code.
- [docs/testing.md](docs/testing.md) says what was tested, and what was not.
