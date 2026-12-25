"""Saving files: nobody ever sees half a file, and nothing about it changes but the text."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

import yamlkeep
from yamlkeep import FileChangedError, LimitError, SaveError
from yamlkeep._save import diff

posix = pytest.mark.skipif(os.name != "posix", reason="needs POSIX")


@pytest.fixture
def path(tmp_path: Path) -> Path:
    p = tmp_path / "a.yaml"
    p.write_bytes(b"a: 1 # c\r\nb: 2")
    return p


def leftovers(p: Path) -> list[str]:
    return [x.name for x in p.parent.iterdir() if x.name.endswith(".tmp")]


def test_save(path: Path) -> None:
    f = yamlkeep.load(path)
    assert not f.save()
    f["a"] = 5
    assert f.save()
    assert path.read_bytes() == b"a: 5 # c\r\nb: 2"
    assert not f.changed
    assert not f.save()
    f["b"] = 3
    assert f.save()
    assert path.read_bytes() == b"a: 5 # c\r\nb: 3"
    assert leftovers(path) == []


def test_save_elsewhere(path: Path, tmp_path: Path) -> None:
    f = yamlkeep.load(path)
    f["a"] = 5
    assert f.save(tmp_path / "new.yaml")
    assert (tmp_path / "new.yaml").read_bytes() == b"a: 5 # c\r\nb: 2"
    assert path.read_bytes() == b"a: 1 # c\r\nb: 2"
    assert f.changed  # the file it came from is still the old one
    g = yamlkeep.loads("x: 1\n")
    with pytest.raises(yamlkeep.EditError, match="save\\(path\\)"):
        g.save()
    g.save(tmp_path / "g.yaml")
    g["x"] = 2
    assert g.save()
    assert (tmp_path / "g.yaml").read_text() == "x: 2\n"


@posix
def test_rights_stay(path: Path) -> None:
    path.chmod(0o640)
    f = yamlkeep.load(path)
    f["a"] = 5
    f.save()
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
    path.chmod(0o755)
    f["a"] = 6
    f.save()
    assert stat.S_IMODE(path.stat().st_mode) == 0o755


@posix
def test_a_symbolic_link_stays_a_link(path: Path, tmp_path: Path) -> None:
    link = tmp_path / "link.yaml"
    link.symlink_to(path)
    f = yamlkeep.load(link)
    f["a"] = 5
    f.save()
    assert link.is_symlink()
    assert path.read_bytes() == b"a: 5 # c\r\nb: 2"


@posix
def test_hard_links_are_refused(path: Path, tmp_path: Path) -> None:
    other = tmp_path / "other.yaml"
    os.link(path, other)
    f = yamlkeep.load(path)
    f["a"] = 5
    with pytest.raises(SaveError, match="2 hard links"):
        f.save()
    assert path.read_bytes() == other.read_bytes() == b"a: 1 # c\r\nb: 2"
    f.save(break_hard_links=True)
    assert path.read_bytes() == b"a: 5 # c\r\nb: 2"
    assert other.read_bytes() == b"a: 1 # c\r\nb: 2"


def test_a_file_that_somebody_else_changed(path: Path) -> None:
    f = yamlkeep.load(path)
    f["a"] = 5
    path.write_bytes(b"a: 99")
    with pytest.raises(FileChangedError, match="changed by somebody else"):
        f.save()
    assert path.read_bytes() == b"a: 99"
    path.unlink()
    with pytest.raises(FileChangedError, match="deleted"):
        f.save()
    assert not path.exists()
    assert leftovers(path) == []


@posix
def test_a_read_only_file(path: Path) -> None:
    if os.geteuid() == 0:
        pytest.skip("root may write everything")
    path.chmod(0o444)
    f = yamlkeep.load(path)
    f["a"] = 5
    with pytest.raises(SaveError, match="read-only"):
        f.save()


def test_a_failed_write_leaves_everything(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = yamlkeep.load(path)
    f["a"] = 5

    def broken(*args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", broken)
    with pytest.raises(OSError, match="disk full"):
        f.save()
    assert path.read_bytes() == b"a: 1 # c\r\nb: 2"
    assert leftovers(path) == []
    assert f.changed


@posix
def test_devices_and_folders_are_refused(tmp_path: Path) -> None:
    f = yamlkeep.loads("a: 1")
    with pytest.raises(SaveError, match="not a regular file"):
        f.save("/dev/null")
    with pytest.raises(OSError):
        f.save(tmp_path)
    with pytest.raises(LimitError):
        yamlkeep.load("/dev/zero", max_bytes=1000)


@posix
def test_killed_in_the_middle(tmp_path: Path) -> None:
    """A process that dies while saving leaves the old text or the new one, never a mix."""
    p = tmp_path / "big.yaml"
    old = "a: 0\n" + "x: |\n" + "  line\n" * 200_000
    p.write_text(old)
    code = f"import yamlkeep\nf = yamlkeep.load({str(p)!r})\nn = 0\nprint('ready', flush=True)\nwhile True:\n    n += 1\n    f['a'] = n\n    f.save()\n"
    env = dict(os.environ, PYTHONPATH=str(Path(yamlkeep.__file__).parent.parent))
    for wait in (0.01, 0.05, 0.11):
        child = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, env=env)
        assert child.stdout is not None
        child.stdout.readline()
        try:
            child.wait(wait)
        except subprocess.TimeoutExpired:
            child.kill()
        child.wait()
        text = p.read_text()
        first, rest = text.split("\n", 1)
        assert first.startswith("a: ")
        assert rest == old.split("\n", 1)[1]


def test_diffs_cannot_control_a_terminal() -> None:
    text = diff(b"a: \x1b[31m\nb: 1\n", b"a: \x1b[31m\nb: \xe2\x80\xae2\r\n", "x\x1b[2J", 3)
    assert "\x1b" not in text
    assert "\u202e" not in text
    assert "\\x1b[31m" in text
    assert "\\u202e2\\x0d" in text
    assert diff(b"a: 1", b"a: 2", "x").endswith("-a: 1\n\\ No newline at end of file\n+a: 2\n\\ No newline at end of file\n")
