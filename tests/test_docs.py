"""Everything that the README and the documentation show must work, and show what really happens."""

from __future__ import annotations

import re
import shlex
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "bench"), str(ROOT / "tools")]

from yamlkeep._cli import main  # noqa: E402

PAGES = ["README.md", *(f"docs/{p.name}" for p in sorted((ROOT / "docs").glob("*.md")))]


def blocks(page: str, language: str) -> list[str]:
    return re.findall(rf"^```{language}\n(.*?)^```$", (ROOT / page).read_text(encoding="utf-8"), re.M | re.S)


@pytest.fixture(autouse=True)
def examples(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for p in (ROOT / "examples").glob("*.yaml"):
        shutil.copy(p, tmp_path)
    (tmp_path / "k8s" / "shop").mkdir(parents=True)
    shutil.copy(ROOT / "examples" / "deployment.yaml", tmp_path / "k8s" / "shop")
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize("page", PAGES)
def test_python(page: str) -> None:
    for code in blocks(page, "python"):
        exec(compile(code, page, "exec"), {})


@pytest.mark.parametrize("page", PAGES)
def test_commands(page: str) -> None:
    for block in blocks(page, "sh"):
        for line in block.splitlines():
            if line.startswith("yamlkeep "):
                want = 1 if "--check" in line else 0
                assert main(shlex.split(line, comments=True)[1:]) == want, line


def test_first_screen(capfdbinary: pytest.CaptureFixture[bytes]) -> None:
    diff = pytest.importorskip("diff", reason="needs ruamel.yaml")
    command = blocks("README.md", "console")[0].removeprefix("$ ")
    ours, theirs = blocks("README.md", "diff")
    text = (ROOT / "examples" / "deployment.yaml").read_text(encoding="utf-8")
    assert diff.compare(text, diff.with_yamlkeep(text)) == (ours, 1)
    assert diff.compare(text, diff.with_ruamel(text)) == (theirs, 17)
    assert diff.compare(text, diff.with_ruamel(text, careful=True))[1] == 16
    assert diff.compare(text, diff.with_ruamel(text, careful=True, tuned=True))[1] == 1
    assert main(shlex.split(command)[1:]) == 0
    shown = capfdbinary.readouterr().out.decode()
    assert [x for x in shown.splitlines() if re.match(r"[-+](?![-+])", x)] == ours.splitlines()


def test_speed_table() -> None:
    """The table in the README holds the numbers that bench/bench.py wrote."""
    row = re.compile(r"^\| (\d+ KB) \| ([\d.]+ ms) \| ([\d.]+ m?s)", re.M)
    ours = row.findall((ROOT / "README.md").read_text(encoding="utf-8"))
    assert ours
    assert ours == row.findall((ROOT / "docs" / "benchmarks.md").read_text(encoding="utf-8"))


def test_real_files_table() -> None:
    """And these are the numbers of bench/real_files.py."""
    row = re.compile(r"^\| ([^|]+) \| (\d+ of \d+ \(\d+%\)) \| ([\d.]+) \| ([\d.]+) \|", re.M)
    ours = row.findall((ROOT / "README.md").read_text(encoding="utf-8").replace("**", ""))
    assert len(ours) == 4
    assert ours == row.findall((ROOT / "docs" / "real-files.md").read_text(encoding="utf-8"))


@pytest.mark.parametrize("page", [*PAGES, "CONTRIBUTING.md", "SECURITY.md", "CHANGELOG.md", "THIRD_PARTY.md"])
def test_links(page: str) -> None:
    text = (ROOT / page).read_text(encoding="utf-8")
    for link in re.findall(r"\]\(([^)\s]+)\)", text):
        if link.startswith("http"):
            continue
        name, _, mark = link.partition("#")
        target = (ROOT / page).parent / name if name else ROOT / page
        assert target.exists(), f"{page}: {link}"
        if mark:
            titles = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.M)
            assert mark in {re.sub(r"[^\w\- ]", "", t.lower()).replace(" ", "-") for t in titles}, f"{page}: {link}"
