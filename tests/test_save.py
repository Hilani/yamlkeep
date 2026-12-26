"""Saving files: nobody ever sees half a file, and nothing about it changes but the text."""

from __future__ import annotations

import errno
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

import yamlkeep
from yamlkeep import FileChangedError, LimitError, SaveError, _save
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


@posix
def test_two_processes_never_undo_each_other(tmp_path: Path) -> None:
    path = tmp_path / "count.yaml"
    path.write_text("n: 0  # counted\n")
    code = f"""
import sys
sys.path.insert(0, {str(Path(yamlkeep.__file__).parent.parent)!r})
import yamlkeep
done = 0
while done < 60:
    f = yamlkeep.load({str(path)!r})
    f["n"] += 1
    try:
        f.save()
        done += 1
    except yamlkeep.FileChangedError:
        pass
"""
    running = [subprocess.Popen([sys.executable, "-c", code]) for _ in range(4)]
    assert [p.wait() for p in running] == [0] * 4
    assert path.read_text() == "n: 240  # counted\n"
    assert os.listdir(tmp_path) == ["count.yaml"]


def test_saving_waits_for_a_lock_but_not_forever(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fcntl = pytest.importorskip("fcntl")
    monkeypatch.setattr(_save, "PATIENCE", 0.05)
    (tmp_path / "a.yaml").write_text("a: 1\n")
    f = yamlkeep.load(tmp_path / "a.yaml")
    f["a"] = 2
    fd = os.open(tmp_path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with pytest.raises(yamlkeep.SaveError, match="has held the lock"):
            f.save()
    finally:
        os.close(fd)
    assert f.save()


def test_problems_with_the_place_are_save_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(yamlkeep.SaveError, match="does not exist"):
        yamlkeep.loads("a: 1\n").save(tmp_path / "no" / "a.yaml")
    path = tmp_path / "a.yaml"
    path.write_text("a: 1\n")
    f = yamlkeep.load(path)
    f["a"] = 2

    def busy(*_: object) -> None:
        raise OSError(errno.EBUSY, "Device or resource busy")

    monkeypatch.setattr(os, "replace", busy)
    with pytest.raises(yamlkeep.SaveError, match="is mounted on its own") as e:
        f.save()
    assert e.value.errno == errno.EBUSY
    assert path.read_text() == "a: 1\n"
    assert os.listdir(tmp_path) == ["a.yaml"]


def test_a_read_only_file_stays_also_for_root(tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text("a: 1\n")
    path.chmod(0o444)
    f = yamlkeep.load(path)
    f["a"] = 2
    with pytest.raises(yamlkeep.SaveError, match="read-only"):
        f.save()


@pytest.mark.skipif(not hasattr(os, "fchown"), reason="needs groups")
def test_a_group_that_cannot_be_kept_gets_no_rights(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "a.yaml"
    path.write_text("a: 1\n")
    path.chmod(0o664)
    f = yamlkeep.load(path)
    f["a"] = 2
    real = os.fstat

    def other_group(fd: int) -> os.stat_result:
        info = list(real(fd))
        info[5] += 1
        return os.stat_result(info)

    def refuse(*_: object) -> None:
        raise PermissionError

    monkeypatch.setattr(os, "fstat", other_group)
    monkeypatch.setattr(os, "fchown", refuse)
    f.save()
    assert stat.S_IMODE(path.stat().st_mode) == 0o644


def test_a_long_insertion_and_a_change_far_below_is_a_quick_diff() -> None:
    before = "".join(f"k{i}: {i}\n" for i in range(40_000))
    after = before.replace("k5: 5\n", "k5: 5\n" + "".join(f"n{i}: 1\n" for i in range(3000))).replace(
        "k39998: 39998", "k39998: x"
    )
    start = time.perf_counter()
    text = diff(before.encode(), after.encode(), "x", 0)
    assert time.perf_counter() - start < 2
    assert text.count("\n+") == 3001 + 1
    assert text.count("\n-") == 1


def test_line_ends_are_shown_only_when_they_matter() -> None:
    assert diff(b"a: 1\r\nb: 1\r\n", b"a: 1\r\nb: 2\r\n", "x", 0) == "--- a/x\n+++ b/x\n@@ -2 +2 @@\n-b: 1\n+b: 2\n"
    assert "+b: 2\\x0d\n" in diff(b"a: 1\nb: 1\n", b"a: 1\nb: 2\r\n", "x", 0)
    assert "+a: 1\\x0d\n" in diff(b"a: 1\n", b"a: 1\r\n", "x", 0)
