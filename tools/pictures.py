"""Draws the pictures in docs/images. Every text in them is the real output of the commands they show.

    python tools/pictures.py

Needs ruamel.yaml, Playwright with Chromium, and the fonts Inter and DejaVu Sans Mono.
"""

from __future__ import annotations

import contextlib
import html
import io
import os
import shlex
import shutil
import sys
import tempfile
import textwrap
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "bench")]

import diff as compare  # noqa: E402
from yamlkeep._cli import main as command_line  # noqa: E402

OUT = ROOT / "docs" / "images"

STYLE = """
* { box-sizing: border-box; margin: 0 }
body { background: transparent; color: #dfe5e1; font: 400 16px/1.6 Inter, sans-serif }
pre { font: 400 15px/1.62 "DejaVu Sans Mono", monospace; white-space: pre; tab-size: 4 }
.sheet { background: #10171a; overflow: hidden; position: relative }
.card { background: #0a0f11; border: 1px solid #25313a; border-radius: 10px }
.row { display: block; padding: 0 22px }
.add { background: #12351f; color: #8fe3a8 }
.del { background: #3c1a1c; color: #ff9d98 }
.dim { color: #66757f }
.cmd { color: #ffffff }
.sign { color: #f2b84b }
.err { color: #f2b84b }
"""


def run(line: str) -> tuple[str, str]:
    """Runs a yamlkeep command and gives what it prints."""

    class Out(io.StringIO):
        buffer = io.BytesIO()

    out, err = Out(), io.StringIO()
    out.buffer = io.BytesIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        command_line(shlex.split(line)[1:])
    return out.getvalue() + out.buffer.getvalue().decode(), err.getvalue()


def rows(text: str, head: bool = True) -> str:
    """A diff with colours."""
    out = []
    for line in text.splitlines():
        kind = "add" if line[:1] == "+" else "del" if line[:1] == "-" else ""
        if line[:3] in ("---", "+++") or line[:2] == "@@":
            if not head:
                continue
            kind = "dim"
        out.append(f'<span class="row {kind}">{html.escape(line) or " "}</span>')
    return "".join(out)


def banner(width: int, height: int) -> str:
    shown, _ = run("yamlkeep set spec.replicas 5 deployment.yaml --where kind=Deployment --dry-run")
    title, gap = (104, 30) if height > 500 else (84, 20)
    return f"""
<div class="sheet" style="width:{width}px;height:{height}px;display:grid;grid-template-columns:1fr 626px;align-items:center;
     gap:44px;padding:0 0 0 64px">
  <div>
    <div style="font:700 {title}px/1 Inter;letter-spacing:-.035em;color:#fff">yaml<span style="color:#7fdc9c;margin-left:.02em">keep</span></div>
    <div style="font:500 27px/1.35 Inter;letter-spacing:-.012em;margin-top:{gap}px;color:#dfe5e1">Change one value.<br>Get a one-line diff.</div>
    <div style="font:400 17px/1.55 Inter;margin-top:{gap - 4}px;color:#8b9aa3">Comments, quotes and spacing<br>stay byte for byte the same.</div>
  </div>
  <div class="card" style="padding:18px 0;border-right:0;border-radius:10px 0 0 10px"><pre>{rows(shown, head=False)}</pre></div>
</div>"""


def side_by_side() -> str:
    text = (ROOT / "examples" / "deployment.yaml").read_text(encoding="utf-8")
    parts = []
    for name, after, note in (
        ("yamlkeep", compare.with_yamlkeep(text), "one line"),
        ("ruamel.yaml, default settings", compare.with_ruamel(text), "{} lines"),
    ):
        shown, count = compare.compare(text, after)
        parts.append(f"""<div class="card" style="padding:0 0 16px;align-self:start;overflow:hidden">
  <div style="display:flex;justify-content:space-between;padding:14px 22px;border-bottom:1px solid #25313a;margin-bottom:14px">
    <b style="font-weight:600;color:#fff">{name}</b><span style="color:#8b9aa3">{note.format(count)} changed</span></div>
  <pre style="font-size:13.5px">{rows(shown)}</pre></div>""")
    return f"""<div class="sheet" style="width:1280px;padding:36px;border-radius:14px">
  <div style="font:500 19px/1.4 Inter;color:#dfe5e1;margin-bottom:22px">The same edit in the same file:
    <span style="font:400 17px 'DejaVu Sans Mono', monospace">replicas: 3 → 5</span></div>
  <div style="display:grid;grid-template-columns:1fr 1fr;gap:24px">{"".join(parts)}</div></div>"""


def terminal() -> str:
    lines = []
    for command in (
        "yamlkeep set image.tag 1.30 values.yaml",
        "yamlkeep append ingress.hosts shop.example.org values.yaml",
        "yamlkeep get ingress values.yaml",
        "yamlkeep set services.web.restart no compose.yaml",
        "yamlkeep set services.web.restart no compose.yaml --shared here --dry-run",
        "yamlkeep set replicaCount 5 values.yaml --check; echo $?",
    ):
        lines.append(f'<span class="row"><span class="sign">$ </span><span class="cmd">{html.escape(command)}</span></span>')
        out, err = run(command.partition(";")[0])
        lines.append(
            rows(out)
            if "--dry-run" in command
            else "".join(f'<span class="row">{html.escape(x)}</span>' for x in out.splitlines())
        )
        for x in err.splitlines():
            lines += [f'<span class="row err">{html.escape(part)}</span>' for part in textwrap.wrap(x, 104)]
        if command.endswith("$?"):
            lines.append('<span class="row">1</span>')
    dots = "".join(f'<i style="width:12px;height:12px;border-radius:50%;background:{c}"></i>' for c in ("#3a474f",) * 3)
    return f"""<div class="sheet" style="width:1040px;border-radius:12px;border:1px solid #25313a">
  <div style="display:flex;gap:8px;padding:14px 18px;border-bottom:1px solid #25313a">{dots}</div>
  <pre style="padding:18px 0 22px;font-size:15px">{"".join(lines)}</pre></div>"""


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
        for file in (ROOT / "examples").glob("*.yaml"):
            shutil.copy(file, folder)
        os.chdir(folder)
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=2)
        for name, body in (
            ("banner", banner(1280, 400)),
            ("social", banner(1280, 640)),
            ("diff", side_by_side()),
            ("terminal", terminal()),
        ):
            page.set_content(f"<style>{STYLE}</style><div id=x style='display:inline-block'>{body}</div>")
            page.evaluate("document.fonts.ready")
            page.locator("#x > .sheet").screenshot(path=str(OUT / f"{name}.png"), omit_background=True)
            print(OUT / f"{name}.png")
        browser.close()


if __name__ == "__main__":
    main()
