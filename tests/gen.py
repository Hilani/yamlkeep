"""Random YAML text in many styles, and random edits. Used by the property tests and the fuzzer."""

from __future__ import annotations

import random
from typing import Any

WORDS = [
    "web",
    "db",
    "a",
    "b",
    "name",
    "image",
    "port",
    "x-y",
    "on",
    "no",
    "1",
    "80",
    "1.10",
    "null",
    "~",
    "true",
    "é",
    "日本",
    "a b",
    "a: b",
    "a #b",
    "#c",
    "- d",
    "",
    " lead",
    "trail ",
    "'q'",
    '"dq"',
    "it's",
    "100%",
    "@at",
    "`t`",
    "{x}",
    "[y]",
    "a,b",
    "!t",
    "&a",
    "*b",
    "|",
    ">",
    "%d",
    "?",
    "-",
    ":",
    "::",
    "a:",
    ":a",
    "---",
    "...",
    "0x1F",
    "0o17",
    "012",
    "1e3",
    "1_000",
    "2001-12-14",
    "12:30:45",
    "=",
    "<<",
    "y",
    "N",
    "\\",
    "\\n",
    "tab\there",
    "nbsp\u00a0x",
    "nel\u0085x",
    "ls\u2028x",
    "bom\ufeffx",
    "bell\x07",
    "https://example.com/a?b=c#d",
    "nginx:1.25",
    "--port=80",
    "foo\tbar",
    "a]",
    "}",
    ",",
    "😀",
    "x" * 90,
]
KEYS = [
    "a",
    "b",
    "c",
    "name",
    "image",
    "ports",
    "env",
    "k1",
    "k2",
    "k3",
    "on",
    "no",
    "a b",
    "x.y/z",
    "é",
    "'q'",
    "1a",
    "http://x",
    "-k",
    "?k",
    ":k",
    "a#b",
    "[k",
    "{k",
    "k,",
    "",
    "null",
    "true",
    "80",
    "a: b",
]


class Style:
    """The habits of one generated file."""

    def __init__(self, r: random.Random) -> None:
        self.step = r.choice([2, 2, 2, 4, 3, 1])
        self.dash = r.choice([0, 2, self.step])
        self.gap = r.choice([2, 2, 2, 4])
        self.comments = r.choice([0, 0.1, 0.4])
        self.flow = r.choice([0, 0.15, 0.5])
        self.eol = r.choice(["\n", "\n", "\n", "\r\n"])
        self.quote = r.choice(["plain", "plain", "mixed", "double", "single"])
        self.anchors = r.random() < 0.25
        self.tags = r.random() < 0.15
        self.explicit = r.choice([0, 0, 0.1])


class Gen:
    def __init__(self, seed: int) -> None:
        self.r = random.Random(seed)
        self.s = Style(self.r)
        self.names: list[str] = []
        self.count = 0

    # -- text

    def file(self) -> str:
        r = self.r
        docs = r.choice([1, 1, 1, 1, 2, 3])
        out = ""
        for i in range(docs):
            self.names = []
            if i or r.random() < 0.3:
                out += "---" + r.choice(["", "", " # doc", " "]) + "\n"
            body = self.lines_before("") + self.root()
            out += body
            if not out.endswith("\n"):
                out += "\n"
            if r.random() < 0.1:
                out += "...\n"
        if r.random() < 0.25:
            out = out[:-1]
        if r.random() < 0.05:
            out = "\ufeff" + out
        return out.replace("\n", self.s.eol)

    def root(self) -> str:
        if self.r.random() < 0.05:
            return self.scalar(0, False, root=True) + "\n"
        if self.r.random() < 0.05:
            return self.flow(0) + "\n"
        return self.block(0, 0, self.r.random() < 0.8)

    def lines_before(self, indent: str) -> str:
        r = self.r
        out = ""
        while r.random() < self.s.comments:
            out += r.choice([indent + "# " + r.choice(["note", "a: b", "- x", "'", "é"]) + "\n", "\n", indent + "#\n", "  \n"])
        return out

    def end(self) -> str:
        r = self.r
        if r.random() < self.s.comments:
            return r.choice([" ", "  ", "\t"]) + "# " + r.choice(["c", "x: y", "'\"", "]"])
        return " " * r.choice([0, 0, 0, 0, 1])

    def props(self) -> str:
        r = self.r
        out = []
        if self.s.anchors and r.random() < 0.15:
            self.count += 1
            name = f"n{self.count}"
            out.append("&" + name)
            self.pending = name
        if self.s.tags and r.random() < 0.1:
            out.append(r.choice(["!x", "!Ref"]))
        r.shuffle(out)
        return "".join(p + " " for p in out)

    def block(self, col: int, depth: int, is_map: bool) -> str:
        """Lines of a block collection at a column. The first line is indented too."""
        r = self.r
        pad = " " * col
        out = ""
        n = r.choice([1, 1, 2, 3, 4])
        keys = r.sample(KEYS, n)
        for i in range(n):
            if i:
                out += self.lines_before(r.choice([pad, pad, " " * r.randrange(0, col + 4)]))
            out += pad
            if is_map:
                key = self.key(keys[i])
                if r.random() < self.s.explicit:
                    out += "? " + key + "\n" + pad + ":" + self.value(col, depth, "key")
                else:
                    out += key + r.choice([":", ":", ":", " :"]) + self.value(col, depth, "key")
            else:
                out += "-" + self.value(col, depth, "dash")
        return out

    def value(self, col: int, depth: int, behind: str) -> str:
        """What follows a colon or a dash, to the end of its last line."""
        r = self.r
        gap = " " * (self.s.gap - 1) if behind == "dash" else r.choice([" ", " ", " ", "   "])
        if self.names and r.random() < 0.1:
            return gap + "*" + r.choice(self.names) + self.end() + "\n"
        self.pending = ""
        props = self.props()
        name, self.pending = self.pending, ""
        try:
            if depth < 4 and r.random() < 0.45:
                is_map = r.random() < 0.6
                if r.random() < self.s.flow:
                    return gap + props + self.flow(col) + self.end() + "\n"
                if behind == "dash" and not props and r.random() < 0.8:
                    inner = col + self.s.gap
                    return gap + self.block(inner, depth + 1, is_map)[inner:]
                inner = col + self.s.step if is_map or behind == "dash" else col + self.s.dash
                return (
                    (gap + props.rstrip() if props else "")
                    + self.end()
                    + "\n"
                    + self.lines_before(" " * inner)
                    + self.block(inner, depth + 1, is_map)
                )
            if r.random() < 0.06:
                return (gap + props.rstrip() if props else "") + self.end() + "\n"
            if r.random() < 0.12:
                return gap + props + self.literal(col)
            return gap + props + self.scalar(col, False) + self.end() + "\n"
        finally:
            if name:
                self.names.append(name)

    def literal(self, col: int) -> str:
        r = self.r
        pad = " " * (col + self.s.step)
        lines = [
            r.choice(["", "echo hi", "  deep", "# not a comment", "a: b", "- x", "last", "'", "trail  "])
            for _ in range(r.randrange(1, 5))
        ]
        first = next((x for x in lines if x), "")
        sign = str(self.s.step) if first.startswith(" ") or r.random() < 0.1 else ""
        head = r.choice("|||>") + sign + r.choice(["", "", "-", "+"])
        return head + self.end() + "\n" + "".join((pad + x if x else "") + "\n" for x in lines)

    def scalar(self, col: int, flow: bool, root: bool = False) -> str:
        from yamlkeep._engine import _lib  # noqa: F401  (only to fail early when the library is missing)

        r = self.r
        roll = r.random()
        if roll < 0.3:
            return r.choice(
                [
                    "1",
                    "42",
                    "-7",
                    "3.14",
                    "1.10",
                    "true",
                    "False",
                    "null",
                    "~",
                    "0x1F",
                    "1e3",
                    ".inf",
                    "-0.0",
                    "0o17",
                    "+5",
                    "012",
                    ".NaN",
                ]
            )
        text = r.choice(WORDS)
        style = self.s.quote if self.s.quote != "mixed" else r.choice(["plain", "double", "single"])
        if style == "plain" and simple(text, flow):
            if roll > 0.95 and not root:
                return text + "\n" + " " * (col + 1 + r.randrange(3)) + "more words"
            return text
        if (style == "single" and text.isprintable()) or (style == "plain" and text.isprintable() and r.random() < 0.5):
            return "'" + text.replace("'", "''") + "'"
        if roll > 0.95 and not root:
            return '"two\n' + " " * (col + 1 + r.randrange(3)) + 'lines\\n"'
        return quoted(text)

    def key(self, text: str, flow: bool = False) -> str:
        if (simple(text, flow) and self.s.quote in ("plain", "mixed", "single")) or (
            simple(text, flow) and self.r.random() < 0.3
        ):
            return text
        return "'" + text.replace("'", "''") + "'" if self.s.quote == "single" else quoted(text)

    def flow(self, col: int, depth: int = 0) -> str:
        r = self.r
        is_map = r.random() < 0.5
        n = r.choice([0, 1, 2, 3])
        items = []
        for key in r.sample(KEYS, n):
            if depth < 2 and r.random() < 0.3:
                v = self.flow(col, depth + 1)
            elif self.names and r.random() < 0.1:
                v = "*" + r.choice(self.names)
            else:
                v = self.scalar(col, True)
            if is_map:
                k = self.key(key, True)
                roll = r.random()
                v = k + ": " + v if roll < 0.9 else k + ":" + v if k[0] in "'\"" else k + " : " + v if roll < 0.95 else k
            elif r.random() < 0.05:
                v = self.key(key, True) + ": " + v
            items.append(v)
        o, c = "{}" if is_map else "[]"
        trail = "," if n and r.random() < 0.15 else ""
        if n and r.random() < 0.3:
            pad = " " * (col + self.s.step)
            lines = "".join(
                self.lines_before(pad) + pad + x + ("," if i < n - 1 or trail else "") + self.end() + "\n"
                for i, x in enumerate(items)
            )
            return o + "\n" + lines + " " * r.choice([col, col, col + 1]) + c
        pad = " " if r.random() < 0.3 and n else ""
        return o + pad + r.choice([", ", ", ", ","]).join(items) + trail + pad + c


def simple(text: str, flow: bool) -> bool:
    """Whether text can surely be written plain and is a string (or at least harmless) that way."""
    if (
        not text
        or text != text.strip()
        or not text.isprintable()
        or text[0] in "-?:,[]{}#&*!|>'\"%@`"
        or text in ("---", "...", "<<")
    ):
        return False
    return (
        ": " not in text
        and " #" not in text
        and not text.endswith(":")
        and not (flow and any(c in text for c in ",[]{}"))
        and not (flow and ":" in text)
    )


def quoted(text: str) -> str:
    out = ""
    for c in text:
        out += {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\t": "\\t"}.get(c) or (c if c.isprintable() else f"\\u{ord(c):04x}")
    return f'"{out}"'


def value(r: random.Random, depth: int = 0) -> Any:
    """A random new value."""
    roll = r.random()
    if depth < 3 and roll < 0.12:
        return {r.choice(KEYS): value(r, depth + 1) for _ in range(r.randrange(4))}
    if depth < 3 and roll < 0.24:
        return [value(r, depth + 1) for _ in range(r.randrange(4))]
    if roll < 0.55:
        return r.choice([0, 1, -5, 10**20, 1.5, 1e16, 1e-7, True, False, None, float("inf"), -0.0, 1.0])
    if roll < 0.7:
        return r.choice(
            [
                "a\nb\n",
                "a\nb",
                "\n",
                "a\n\n",
                "  x\ny\n",
                "\ttab\nz\n",
                "a\n\nb\n",
                "\n\na",
                "x \n y\n",
                "# c\n- d\n",
                "a\r\nb",
                "é\n日本\n",
                "---\n",
                "a\n---\nb\n",
            ]
        )
    return r.choice(WORDS)


def paths(value: Any, base: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    """All paths in plain data."""
    out = [base]
    if isinstance(value, dict):
        for k, v in value.items():
            out += paths(v, (*base, k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            out += paths(v, (*base, i))
    return out
