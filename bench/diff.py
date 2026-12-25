"""Changes one value with yamlkeep and with ruamel.yaml, and shows both diffs.

python bench/diff.py                                       examples/deployment.yaml, replicas: 5
python bench/diff.py values.yaml image.tag '"1.30"'        your file, a path, and the new value as YAML
"""

from __future__ import annotations

import difflib
import io
import sys
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "python"))

import yamlkeep  # noqa: E402


def with_yamlkeep(text: str, path: str = "spec.replicas", value: Any = 5) -> str:
    file = yamlkeep.loads(text)
    file.documents[0].set(path, value)
    return file.text


def with_ruamel(
    text: str, path: str | tuple[Any, ...] = "spec.replicas", value: Any = 5, *, careful: bool = False, tuned: bool = False
) -> str:
    y = YAML()
    if careful:
        y.preserve_quotes = True
        y.width = 4096
    if tuned:  # these numbers fit this file, and other files need others
        y.indent(mapping=2, sequence=4, offset=2)
    documents = list(y.load_all(text))
    *way, last = yamlkeep.parse_path(path) if isinstance(path, str) else path
    place = documents[0]
    for step in way:
        place = place[step]
    place[last] = value
    out = io.StringIO()
    y.dump_all(documents, out)
    return out.getvalue()


def compare(before: str, after: str) -> tuple[str, int]:
    lines = list(difflib.unified_diff(before.splitlines(True), after.splitlines(True), n=0))[2:]
    return "".join(line for line in lines if not line.startswith("@@")), sum(line.startswith("+") for line in lines)


def main() -> None:
    name, path, value = sys.argv[1:] or (str(ROOT / "examples" / "deployment.yaml"), "spec.replicas", "5")
    text = Path(name).read_text(encoding="utf-8")
    edit = path, yamlkeep.loads(value).root
    for title, after in [
        ("yamlkeep", with_yamlkeep(text, *edit)),
        ("ruamel.yaml, default settings", with_ruamel(text, *edit)),
        ("ruamel.yaml, preserve_quotes=True and width=4096", with_ruamel(text, *edit, careful=True)),
        ("ruamel.yaml, the same and indent(mapping=2, sequence=4, offset=2)", with_ruamel(text, *edit, careful=True, tuned=True)),
    ]:
        diff, count = compare(text, after)
        print(f"{title}: {count} {'line' if count == 1 else 'lines'} changed\n\n{diff}")


if __name__ == "__main__":
    main()
