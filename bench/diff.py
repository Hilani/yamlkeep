"""Changes one value in examples/deployment.yaml with yamlkeep and with ruamel.yaml, and shows both diffs.

python bench/diff.py
"""

from __future__ import annotations

import difflib
import io
import sys
from pathlib import Path

from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "python"))

import yamlkeep  # noqa: E402


def with_yamlkeep(text: str) -> str:
    file = yamlkeep.loads(text)
    file.documents[0]["spec"]["replicas"] = 5
    return file.text


def with_ruamel(text: str, careful: bool = False, tuned: bool = False) -> str:
    y = YAML()
    if careful:
        y.preserve_quotes = True
        y.width = 4096
    if tuned:  # these numbers fit this file, and other files need others
        y.indent(mapping=2, sequence=4, offset=2)
    documents = list(y.load_all(text))
    documents[0]["spec"]["replicas"] = 5
    out = io.StringIO()
    y.dump_all(documents, out)
    return out.getvalue()


def compare(before: str, after: str) -> tuple[str, int]:
    lines = list(difflib.unified_diff(before.splitlines(True), after.splitlines(True), n=0))[2:]
    return "".join(line for line in lines if not line.startswith("@@")), sum(line.startswith("+") for line in lines)


def main() -> None:
    text = (ROOT / "examples" / "deployment.yaml").read_text(encoding="utf-8")
    for name, after in [
        ("yamlkeep", with_yamlkeep(text)),
        ("ruamel.yaml, default settings", with_ruamel(text)),
        ("ruamel.yaml, preserve_quotes=True and width=4096", with_ruamel(text, careful=True)),
        ("ruamel.yaml, the same and indent(mapping=2, sequence=4, offset=2)", with_ruamel(text, careful=True, tuned=True)),
    ]:
        diff, count = compare(text, after)
        print(f"{name}: {count} {'line' if count == 1 else 'lines'} changed\n\n{diff}")


if __name__ == "__main__":
    main()
