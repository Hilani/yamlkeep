"""The command line, as scripts see it: output and exit status."""

from __future__ import annotations

import errno
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import yamlkeep
from yamlkeep._cli import main

TWO = 'kind: Deployment\nmetadata: {name: web}\nspec:\n  replicas: 3 # c\n  tag: 1.10\n  image: "nginx:1.25"\n---\nkind: Service\nmetadata: {name: web}\nspec:\n  ports: [80]\n'


@pytest.fixture(autouse=True)
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    Path("a.yaml").write_text("a: 1 # c\nb:\n  - x\ns: '1.9'\n")
    Path("two.yaml").write_text(TWO)
    return tmp_path


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    status = main(args)
    out, err = capsys.readouterr()
    return status, out, err


def test_get(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(capsys, "get", "a", "a.yaml") == (0, "1\n", "")
    assert run(capsys, "get", "b[0]", "a.yaml") == (0, "x\n", "")
    assert run(capsys, "get", "b", "a.yaml") == (0, '["x"]\n', "")
    assert run(capsys, "get", "s", "a.yaml") == (0, "1.9\n", "")
    assert run(capsys, "get", "s", "a.yaml", "--json") == (0, '"1.9"\n', "")
    assert run(capsys, "get", ".", "a.yaml") == (0, '{"a": 1, "b": ["x"], "s": "1.9"}\n', "")
    assert run(capsys, "get", "z", "a.yaml") == (3, "", "yamlkeep: a.yaml: 'z' is not there\n")
    assert run(capsys, "get", "z", "a.yaml", "--default", "none") == (0, "none\n", "")
    assert run(capsys, "get", "spec.tag", "two.yaml", "--doc", "0") == (0, "1.10\n", "")
    assert run(capsys, "get", "kind", "two.yaml", "--all-docs") == (0, "Deployment\nService\n", "")
    status, _, err = run(capsys, "get", "kind", "two.yaml")
    assert status == 4
    assert "2 documents" in err


def test_set(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(capsys, "set", "a", "5", "a.yaml") == (0, "", "")
    assert run(capsys, "set", "s", "1.10", "a.yaml") == (0, "", "")
    assert run(capsys, "set", "b[0]", "true", "a.yaml") == (0, "", "")
    assert Path("a.yaml").read_text() == "a: 5 # c\nb:\n  - 'true'\ns: '1.10'\n"
    assert run(capsys, "set", "a", "5", "a.yaml", "--string")[0] == 0
    assert run(capsys, "set", "b", "{x: [1, 2]}", "a.yaml", "--yaml")[0] == 0
    assert Path("a.yaml").read_text() == "a: '5' # c\nb:\n  x:\n    - 1\n    - 2\ns: '1.10'\n"
    status, _, err = run(capsys, "set", "b", "5", "a.yaml")
    assert status == 4
    assert "--yaml" in err


def test_set_does_not_invent_keys(capsys: pytest.CaptureFixture[str]) -> None:
    before = Path("a.yaml").read_text()
    assert run(capsys, "set", "aa", "5", "a.yaml") == (3, "", "yamlkeep: a.yaml: 'aa' is not there\n")
    assert Path("a.yaml").read_text() == before
    assert run(capsys, "set", "x.y", "5", "a.yaml", "--create")[0] == 0
    assert Path("a.yaml").read_text() == before + "x:\n  'y': 5\n"


def test_numbers_are_written_as_typed(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(capsys, "set", "spec.tag", "1.20", "two.yaml", "--doc", "0")[0] == 0
    assert "tag: 1.20\n" in Path("two.yaml").read_text()
    assert run(capsys, "set", "spec.tag", "1.2", "two.yaml", "--doc", "0")[0] == 0
    assert "tag: 1.2\n" in Path("two.yaml").read_text()


def test_where(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(
        capsys, "set", "spec.replicas", "5", "two.yaml", "a.yaml", "--where", "kind=Deployment", "--where", "metadata.name=web"
    ) == (0, "", "")
    assert Path("two.yaml").read_text() == TWO.replace("replicas: 3", "replicas: 5")
    assert run(capsys, "set", "spec.replicas", "5", "two.yaml", "--where", "kind=Nothing") == (
        3,
        "",
        "yamlkeep: no document fits --where\n",
    )
    assert run(capsys, "get", "metadata.name", "two.yaml", "--where", "spec.tag=1.10")[1] == "web\n"
    assert run(capsys, "get", "a", "a.yaml", "--where", "a")[0] == 2


def test_dry_run_and_check(capsys: pytest.CaptureFixture[str]) -> None:
    before = Path("a.yaml").read_text()
    status, out, _ = run(capsys, "set", "a", "5", "a.yaml", "--dry-run")
    assert status == 0
    assert out == "--- a/a.yaml\n+++ b/a.yaml\n@@ -1,4 +1,4 @@\n-a: 1 # c\n+a: 5 # c\n b:\n   - x\n s: '1.9'\n"
    assert run(capsys, "set", "a", "5", "a.yaml", "--check") == (1, "", "yamlkeep: a.yaml is not as asked\n")
    assert run(capsys, "set", "a", "1", "a.yaml", "--check") == (0, "", "")
    status, out, _ = run(capsys, "set", "a", "5", "a.yaml", "--check", "-n")
    assert status == 1
    assert "+a: 5 # c" in out
    assert Path("a.yaml").read_text() == before


def test_delete_and_append(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(capsys, "append", "b", "5", "a.yaml")[0] == 0
    assert run(capsys, "append", "b", "x", "a.yaml", "--unique")[0] == 0
    assert run(capsys, "append", "b", "{k: v}", "a.yaml", "--yaml")[0] == 0
    assert run(capsys, "append", "spec.ports", "443", "two.yaml", "--doc", "1")[0] == 0
    assert Path("a.yaml").read_text() == "a: 1 # c\nb:\n  - x\n  - '5'\n  - k: v\ns: '1.9'\n"
    assert "ports: [80, 443]" in Path("two.yaml").read_text()
    assert run(capsys, "delete", "b[1]", "a.yaml")[0] == 0
    assert run(capsys, "delete", "b[7]", "a.yaml")[0] == 3
    assert run(capsys, "delete", "b[7]", "a.yaml", "--missing-ok")[0] == 0
    assert run(capsys, "append", "a", "1", "a.yaml")[0] == 4
    Path("c.yaml").write_text("# about a\na: 1\nb: 2\n")
    assert run(capsys, "delete", "a", "c.yaml", "--with-comments")[0] == 0
    assert Path("c.yaml").read_text() == "b: 2\n"


def test_many_files_all_or_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    Path("d").mkdir()
    for name in ("d/1.yaml", "d/2.yaml"):
        Path(name).write_text("v: 1\n")
    Path("d/3.yaml").write_text("w: 1\n")
    status, _, err = run(capsys, "set", "v", "2", "d/*.yaml")
    assert status == 3
    assert err == "yamlkeep: d/3.yaml: 'v' is not there\nyamlkeep: nothing was written\n".replace("/", os.sep)
    assert Path("d/1.yaml").read_text() == "v: 1\n"
    Path("d/3.yaml").unlink()
    assert run(capsys, "set", "v", "2", "d/*.yaml", "d/1.yaml")[0] == 0
    assert Path("d/1.yaml").read_text() == Path("d/2.yaml").read_text() == "v: 2\n"
    status, out, _ = run(capsys, "get", "v", "**/*.yaml", "--default", "-", "--all-docs")
    assert status == 0
    assert f"{Path('d/1.yaml')}: 2\n" in out


def test_status_for_bad_files(capsys: pytest.CaptureFixture[str]) -> None:
    Path("bad.yaml").write_text("a: [1\n")
    assert run(capsys, "get", "a", "bad.yaml") == (5, "", "yamlkeep: bad.yaml:1:4: this bracket is never closed\n")
    assert run(capsys, "get", "a", "nothing.yaml") == (6, "", "yamlkeep: nothing.yaml: No such file or directory\n")
    assert run(capsys, "get", "a", "no*.yaml") == (6, "", "yamlkeep: no file matches no*.yaml\n")
    assert run(capsys, "get", "a", "a.yaml", "--max-bytes", "3")[0] == 5
    assert run(capsys, "get", "a..b", "a.yaml")[0] == 2
    with pytest.raises(SystemExit) as e:
        main(["get"])
    assert e.value.code == 2


def test_standard_input(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    def pipe(data: bytes) -> None:
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))

    pipe(b"a: 1\r\n")
    assert run(capsys, "set", "a", "2", "-")[:2] == (0, "a: 2\r\n")
    pipe(b"a: 1\n")
    assert run(capsys, "get", "a", "-") == (0, "1\n", "")
    pipe(b"")
    assert run(capsys, "set", "a", "2", "-", "--create")[:2] == (0, "a: 2\n")


def test_shared(capsys: pytest.CaptureFixture[str]) -> None:
    Path("s.yaml").write_text("x: &x {i: 1}\ny:\n  <<: *x\nz: *x\n")
    assert run(capsys, "set", "y.i", "2", "s.yaml")[0] == 4
    assert run(capsys, "set", "y.i", "2", "s.yaml", "--shared", "here")[0] == 0
    assert run(capsys, "set", "z.i", "3", "s.yaml", "--shared", "everywhere")[0] == 0
    assert Path("s.yaml").read_text() == "x: &x {i: 3}\ny:\n  <<: *x\n  i: 2\nz: *x\n"


def test_loose_keys(capsys: pytest.CaptureFixture[str]) -> None:
    Path("k.yaml").write_text('80: a\n"443": b\non: c\n')
    assert run(capsys, "get", "80", "k.yaml")[1] == "a\n"
    assert run(capsys, "get", "443", "k.yaml")[1] == "b\n"
    assert run(capsys, "get", "on", "k.yaml")[1] == "c\n"


def test_a_screen_never_gets_control_codes() -> None:
    pty = pytest.importorskip("pty")
    Path("evil.yaml").write_text('a: "\\e[31mred\\e]0;title\\a"\n')
    parent, child = pty.openpty()
    env = dict(os.environ, PYTHONPATH=str(Path(yamlkeep.__file__).parent.parent))
    done = subprocess.run(
        [sys.executable, "-m", "yamlkeep", "get", "a", "evil.yaml"], stdout=child, stderr=subprocess.PIPE, env=env
    )
    # macOS throws away what nobody has read when the last writer is gone.
    shown = os.read(parent, 1000)
    os.close(child)
    os.close(parent)
    assert done.returncode == 0
    assert b"\x1b" not in shown
    assert b"\\x1b[31mred" in shown


def test_module_and_version() -> None:
    env = dict(os.environ, PYTHONPATH=str(Path(yamlkeep.__file__).parent.parent))
    out = subprocess.run([sys.executable, "-m", "yamlkeep", "--version"], capture_output=True, text=True, env=env)
    assert out.stdout == f"yamlkeep {yamlkeep.__version__}\n"
    # A reader that closes early, as `| head -1` does, is not an error.
    many = subprocess.run(
        f"{sys.executable} -m yamlkeep get a {'a.yaml ' * 1} --default x | true",
        shell=True,
        capture_output=True,
        text=True,
        env=env,
    )
    assert many.stderr == ""


def test_yaml_values_go_in_as_typed(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(capsys, "set", "b", "{tag: 1.20, big: 0x1F}", "a.yaml", "--yaml")[0] == 0
    assert "  tag: 1.20\n  big: 0x1F\n" in Path("a.yaml").read_text()
    before = Path("a.yaml").read_text()
    for value in ("!Ref x", "&a x", "[!Ref A]"):
        status, _, err = run(capsys, "set", "a", value, "a.yaml", "--yaml")
        assert status == 4
        assert "cannot have anchors, aliases or tags" in err
    for value in ("[1", "a: 1\n---\nb: 2", "# c", "1, 2", "1]", ""):
        status, _, err = run(capsys, "set", "a", value, "a.yaml", "--yaml")
        assert status == 2, value
        assert "VALUE" in err
        assert "a.yaml" not in err
    assert Path("a.yaml").read_text() == before


def test_ansible_booleans(capsys: pytest.CaptureFixture[str]) -> None:
    Path("pb.yml").write_text("- become: yes\n  gather: 'yes'\n")
    assert run(capsys, "set", "[0].become", "no", "pb.yml")[0] == 0
    assert Path("pb.yml").read_text() == "- become: no\n  gather: 'yes'\n"
    assert run(capsys, "set", "[0].become", "true", "pb.yml")[0] == 0
    assert run(capsys, "set", "[0].gather", "true", "pb.yml")[0] == 0
    assert Path("pb.yml").read_text() == "- become: true\n  gather: 'true'\n"


def test_every_bad_file_is_named(capsys: pytest.CaptureFixture[str]) -> None:
    for name in ("b1.yaml", "b2.yaml"):
        Path(name).write_text("w: 1\n")
    Path("b3.yaml").write_text("v: 1\n")
    status, out, err = run(capsys, "get", "v", "b1.yaml", "b2.yaml", "b3.yaml")
    assert status == 3
    assert out == "b3.yaml: 1\n"
    assert err.count("'v' is not there") == 2
    assert run(capsys, "set", "v", "2", "b1.yaml", "b2.yaml", "b3.yaml")[2].count("'v' is not there") == 2


def test_empty_file(capsys: pytest.CaptureFixture[str]) -> None:
    Path("e.yaml").write_text("")
    assert run(capsys, "get", "a", "e.yaml") == (3, "", "yamlkeep: e.yaml: the text has no document\n")
    assert run(capsys, "get", "a", "e.yaml", "--default", "x") == (0, "x\n", "")
    assert run(capsys, "get", ".", "e.yaml", "--default", "x") == (0, "x\n", "")


def test_quoted_equals_sign(capsys: pytest.CaptureFixture[str]) -> None:
    Path("q.yaml").write_text('l: {"a=b": x=1}\nv: 1\n')
    assert run(capsys, "get", "v", "q.yaml", "--where", 'l."a=b"=x=1') == (0, "1\n", "")


@pytest.mark.skipif(os.name != "posix", reason="needs POSIX")
def test_a_batch_does_not_stop_in_the_middle(capsys: pytest.CaptureFixture[str]) -> None:
    for name in ("1.yml", "3.yml"):
        Path(name).write_text("v: 1\n")
    Path("2.yml").symlink_to("1.yml")
    assert run(capsys, "set", "v", "2", "*.yml", "./3.yml") == (0, "", "")
    assert Path("1.yml").read_text() == Path("3.yml").read_text() == "v: 2\n"
    os.link("3.yml", "4.yml")
    status, _, err = run(capsys, "set", "v", "3", "*.yml")
    assert status == 6
    assert "hard links" in err
    assert err.endswith("nothing was written\n")
    assert Path("1.yml").read_text() == "v: 2\n"
    Path("2.yml").unlink()
    Path("4.yml").unlink()
    status, _, err = run(capsys, "set", "v", "3", "1.yml", "--check")
    assert status == 1


def test_letters_that_the_terminal_does_not_know() -> None:
    Path("u.yaml").write_text("a: é\nb: 1\n", encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(Path(yamlkeep.__file__).parent.parent), PYTHONIOENCODING="ascii")
    done = subprocess.run([sys.executable, "-m", "yamlkeep", "set", "b", "2", "u.yaml", "-n"], capture_output=True, env=env)
    assert done.returncode == 0
    assert " a: é\n" in done.stdout.decode()


def test_values_that_look_like_options(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    p = tmp_path / "a.yaml"
    p.write_text("args: [--debug]\n")
    with pytest.raises(SystemExit) as e:
        main(["append", "args", "--port=80", str(p)])
    assert e.value.code == 2
    assert "put -- in front" in capsys.readouterr().err
    assert main(["append", "args", "--", "--port=80", str(p)]) == 0
    assert p.read_text() == "args: [--debug, --port=80]\n"


def test_small_faults(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    p = tmp_path / "a.yaml"
    p.write_text("a: {b: .inf, c: .nan}\nd: {1: x, '1': y}\non: True\nn: 1\n")
    for size in ("-5", "x", ""):
        with pytest.raises(SystemExit) as e:
            main(["get", "a", str(p), "--max-bytes", size])
        assert e.value.code == 2
    assert main(["get", "n", str(p), "--max-bytes", "9" * 30]) == 0
    capsys.readouterr()
    assert main(["get", "a", str(p)]) == 0
    assert json.loads(capsys.readouterr().out) == {"b": ".inf", "c": ".nan"}
    assert main(["get", "d", str(p)]) == 4
    assert "look the same in JSON" in capsys.readouterr().err
    for want in ("True", "true"):
        assert main(["get", "n", str(p), "--where", f"on={want}"]) == 0


def test_a_template_is_not_yaml(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    p = tmp_path / "a.yaml"
    p.write_text("a: 1\n{{- if .Values.x }}\nb: 2\n{{- end }}\n")
    assert main(["get", "a", str(p)]) == 5
    assert "a template is only YAML after it is filled in" in capsys.readouterr().err


def test_a_reader_that_is_gone_on_windows() -> None:
    from yamlkeep import _cli

    with pytest.raises(BrokenPipeError), _cli.reader():
        raise OSError(errno.EINVAL, "Invalid argument")
    with pytest.raises(PermissionError), _cli.reader():
        raise PermissionError(errno.EACCES, "no")
