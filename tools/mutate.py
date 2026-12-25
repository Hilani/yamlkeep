"""Breaks the engine on purpose, one place at a time, and checks that the tests notice.

    python tools/mutate.py [--only TEXT]

Each mutant is built in a copy of the repository. A mutant of the engine gets the Blood tests first,
and every mutant gets the Python tests until the first failure.
A mutant that survives is a hole in the tests.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    import resource
except ImportError:  # Windows
    resource = None  # type: ignore[assignment]

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from build import find_blood  # noqa: E402

# What breaks, the file, the text to find (it must be there once), and what to put in its place.
MUTANTS = [
    (
        "the check accepts every edit",
        "core/verify.blood",
        "    let c = Check {",
        "    if true { return true }\n    let c = Check {",
    ),
    ("the check ignores aliases", "core/verify.blood", "return c.twin[p.target.to_u64()] == q.target", "return true"),
    ("the check ignores scalars", "core/verify.blood", "c.a.type_of(c.sa, x) == c.b.type_of(c.sb, y) && ", "true || "),
    ("no space is needed in front of a comment", "core/parse.blood", "(at == line || is_space(src[at - 1]))", "true"),
    (
        "a tab may indent a list",
        "core/parse.blood",
        'if tab { fail syntax(start, "a tab cannot be used for indentation") }\n            return',
        "return",
    ),
    (
        "two anchors on one node are fine",
        "core/parse.blood",
        'if n.anchor_end > 0 { fail syntax(props.anchor_at.to_u64(), "this node has two anchors") }',
        "",
    ),
    ("depth has no limit", "core/parse.blood", "if p.depth > p.limits.depth {", "if false {"),
    ("nodes have no limit", "core/parse.blood", "if id >= p.limits.nodes ||", "if"),
    (
        "folded lines join without a space",
        "core/scalar.blood",
        "p.tree.arena.push_byte(' ')\n        } else {",
        "\n        } else {",
    ),
    (
        "literal text loses its last line break",
        "core/scalar.blood",
        "if any && ended && chomp != '-'",
        "if any && ended && chomp == '+'",
    ),
    ("pairs of JSON escapes are not joined", "core/scalar.blood", "if low >= 0xDC00 && low < 0xE000 {", "if false {"),
    (
        "012 is a string",
        "core/resolve.blood",
        "if i == t.len() { return if whole > 0 { .Int } else { .Str } }",
        "if i == t.len() { return if whole > 0 && !(whole > 1 && t[0] == '0') { .Int } else { .Str } }",
    ),
    (
        "no and yes are written without quotes",
        "core/resolve.blood",
        'one_of(w, b"y", b"n", b"no") || one_of(w, b"yes", b"on", b"off") || ',
        "",
    ),
    ("dates are written without quotes", "core/resolve.blood", "    is_date(t)\n}", "    false\n}"),
    ("text with a colon is written without quotes", "core/emit.blood", "plain_end(t, 0, flow) == t.len() && ", ""),
    (
        "control characters are not escaped",
        "core/emit.blood",
        "if c < 0x20 && c != '\\n' && c != '\\t' || c == 0x7F { return true }",
        "",
    ),
    (
        "line breaks are always \\n",
        "core/emit.blood",
        "    if l.eol != 1 { out.push_byte('\\r') }\n    if l.eol != 3 { out.push_byte('\\n') }",
        "    out.push_byte('\\n')",
    ),
    ("indentation is always 2", "core/emit.blood", "out.step = winner(votes.step, 2)", "out.step = 2"),
    ("deleting leaves the comma", "core/plan.blood", "if prev_comma is .Some(at) { cut(mut out, at, at + 1) }", ""),
    ("deleting the last item leaves nothing", "core/plan.blood", 'put_str(mut out, at, at, " $empty")', ""),
    ("comments below a value are forgotten", "core/plan.blood", "    if least > text - i { i } else { at }", "    at"),
    (
        "a new value after a comment removes it",
        "core/plan.blood",
        "        cut(mut out, if absent { from } else { std.num.min(at, from) }, to)",
        "        cut(mut out, if absent { from } else { std.num.min(at, from) }, line_end(src, to))",
    ),
    (
        "a duplicate key is accepted",
        "core/read.blood",
        ".Refuse => fail Error { kind: .Ambiguous, msg: \"the key '${clip(want.text)}' is in this mapping twice\", at: e.start.to_u64() }\n                .First => return found",
        ".Refuse => return found\n                .First => return found",
    ),
    (
        "aliases expand without a limit",
        "core/read.blood",
        "    x.fuel -= cost\n",
        "",
    ),
    ("merged keys win over own keys", "core/read.blood", "            if seen.contains(name) { continue }\n", ""),
    ("shared values change silently", "core/doc.blood", "if p.via != NONE && o.shared != .Everywhere {", "if false {"),
    ("anchors in use can be deleted", "core/doc.blood", "    if !used { return }\n", "    if true { return }\n"),
    (
        "a failed list of edits is not undone",
        "core/sync.blood",
        "            d.tree = parse(src, d.rules.limits, d.rules.seed)?\n            d.src = move src\n",
        "",
    ),
    ("the other of two equal keys comes back", "core/doc.blood", "for _ in 1..count {", "for _ in 1..1u64 {"),
    (
        "a key that holds itself has no end",
        "core/read.blood",
        "fuel: some, depth: depth + 4 }",
        "fuel: some, depth: 0 }",
    ),
    (
        "a shorter text can turn into a number",
        "core/plan.blood",
        "        if !plain_ok(words.view_of(), n.parent != NONE && t.node(n.parent).style == .Flow) { return false }\n",
        "",
    ),
    (
        "the last line break of a folded text is forgotten",
        "core/plan.blood",
        "    if new.is_empty() && places[head] == places[a.len() - tail] { return false }\n",
        "",
    ),
    (
        "comments go to the wrong item",
        "core/sync.blood",
        "        let pairs = partners(s, id, val, (i, j), (x, y))",
        "        let pairs: Vec<(u64, u64)> = []",
    ),
    (
        "long lists do not line up",
        "core/sync.blood",
        "for p in milestones(a, b, (head, head), (head + n, head + m)) {",
        "for p in milestones(a, b, (head, head), (head, head)) {",
    ),
    (
        "the index finds nothing",
        "core/read.blood",
        "            found = .Some(i)\n        }\n        if found.is_some() { return found }",
        "        }\n        if found.is_some() { return found }",
    ),
    (
        "a copy loses its tag",
        "core/read.blood",
        '        if !known { fail Error { kind: .Unsupported, msg: "the tag',
        '        if false { fail Error { kind: .Unsupported, msg: "the tag',
    ),
    ("a copy of yes gets quotes", "core/emit.blood", "v.tree.node(v.id).style == .Plain && typed_elsewhere(t)", "false"),
    (
        "a changed word writes the whole text anew",
        "core/plan.blood",
        "if blocks && plan_patch(t, src, p.node, v, mut out) { return }",
        "",
    ),
    ("deleting leaves two gaps", "core/plan.blood", "if neat { tidy(", "if false { tidy("),
    (
        "a new entry is glued to the next one",
        "core/plan.blood",
        "if blocks && is_spaced(t, src, c) { look.push_eol(mut lines) }",
        "",
    ),
    ("nobody waits for a lock", "python/yamlkeep/_save.py", "fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)", "pass"),
    (
        "a merged value comes back silently",
        "core/doc.blood",
        "    if merged(d.tree, d.src, p.parent, step, d.rules, 0, mut fuel)?.is_some() {",
        "    if false {",
    ),
    ("a shared place gets two values", "core/sync.blood", "if seen.contains(now) {", "if false {"),
    ("merge keys cost nothing", "core/read.blood", "        fuel -= list.len() + 1\n", ""),
    ("a wider file mode after a failed chown", "python/yamlkeep/_save.py", "mode = mode & ~0o070 | (mode & 0o007) << 3", "pass"),
    ("removed values still answer", "python/yamlkeep/_document.py", "raise StaleError(", "return StaleError("),
    ("positions are off by one", "core/tree.blood", "    let col: u64 = 1\n", "    let col: u64 = 0\n"),
    ("saving ignores changes by others", "python/yamlkeep/_save.py", "if now != expect:", "if False:"),
    ("saving forgets the rights of the file", "python/yamlkeep/_save.py", "    os.fchmod(fd, mode)", "    pass"),
    (
        "diffs show control characters",
        "python/yamlkeep/_save.py",
        'if c == "\\t" or c.isprintable() else _escape(c)',
        "if True else _escape(c)",
    ),
]


def small() -> None:
    """Some mutants eat memory without end."""
    if resource:
        resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", default="", help="run only mutants whose name holds this text")
    only = parser.parse_args().only
    caught, survived, unclear = 0, [], []
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "repo"
        skip = shutil.ignore_patterns(".git", ".blood", "corpus", "fuzz-failures", "__pycache__")
        shutil.copytree(ROOT, copy, ignore=skip)
        if (ROOT / "tests" / "corpus").exists():
            (copy / "tests" / "corpus").symlink_to(ROOT / "tests" / "corpus")
        test = [sys.executable, "-m", "pytest", "-x", "-q", "--seeds", "600", "-p", "no:cacheprovider"]
        subprocess.run([sys.executable, "tools/build.py"], cwd=copy, check=True, stdout=subprocess.DEVNULL)
        if subprocess.run(test, check=False, cwd=copy, stdout=subprocess.DEVNULL).returncode:
            raise SystemExit("the tests fail without any mutant")
        library = next((copy / "python" / "yamlkeep").glob("libyamlkeep.*"))
        good = library.read_bytes()
        for name, file, old, new in MUTANTS:
            if only not in name:
                continue
            path = copy / file
            text = path.read_text(encoding="utf-8")
            if text.count(old) != 1:
                raise SystemExit(f"{name}: the text to change is {text.count(old)} times in {file}")
            path.write_text(text.replace(old, new), encoding="utf-8")
            start = time.monotonic()
            engine = file.startswith("core/")
            built = (
                not engine
                or not subprocess.run([sys.executable, "tools/build.py"], check=False, cwd=copy, capture_output=True).returncode
            )
            blood = (
                built
                and engine
                and subprocess.run(
                    [find_blood(), "test", "core", "--release"], check=False, cwd=copy, capture_output=True, text=True
                )
            )
            done = (
                subprocess.run(
                    test, check=False, cwd=copy, capture_output=True, text=True, preexec_fn=small if resource else None
                )
                if built
                else None
            )
            path.write_text(text, encoding="utf-8")
            if engine:
                library.unlink()
                library.write_bytes(good)
            if done is None:
                unclear.append(name)
                verdict = "does not build"
            elif done.returncode or (blood and blood.returncode):
                caught += 1
                by = []
                if blood and blood.returncode:
                    by.append("the Blood tests")
                if done.returncode:
                    failed = next((x for x in done.stdout.splitlines() if x.startswith("FAILED")), "a crash")
                    by.append(failed.removeprefix("FAILED ").split(" - ")[0])
                verdict = "caught by " + " and ".join(by)
            else:
                survived.append(name)
                verdict = "SURVIVED"
            print(f"{name}: {verdict} ({time.monotonic() - start:.0f} s)", flush=True)
    print(f"\n{caught} caught, {len(survived)} survived, {len(unclear)} did not build")
    return 1 if survived or unclear else 0


if __name__ == "__main__":
    sys.exit(main())
