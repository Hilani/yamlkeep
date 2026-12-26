"""Builds the engine into python/yamlkeep. Needs Blood 0.0.22 on the path or in ~/.blood/bin.

    python tools/build.py [--portable]

`--portable` targets the oldest processors of the platform instead of recent ones. Wheels are built
this way. Adapted from bpypdf (BSD-3-Clause), see THIRD_PARTY.md.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUFFIX = {"win32": "dll", "darwin": "dylib"}.get(sys.platform, "so")


def find_blood() -> str:
    home = Path.home() / ".blood" / "bin" / "blood"
    blood = shutil.which("blood") or (str(home) if home.exists() else None)
    if not blood:
        raise SystemExit("Blood 0.0.22 is needed to build yamlkeep from source: https://github.com/anomalyco/blood")
    return blood


def build(portable: bool = False, out: Path | None = None) -> Path:
    out = out or ROOT / "python" / "yamlkeep" / f"libyamlkeep.{SUFFIX}"
    # Built next to the target and moved over it, so a running process keeps its open library.
    temporary = out.with_name(f"new-{os.getpid()}.{SUFFIX}")
    env = dict(os.environ, **({"BLOOD_CPU": "generic"} if portable else {}))
    blood = find_blood()
    # The tests of the engine need two packages, and Blood checks them before every build. It downloads
    # them only the first time.
    if subprocess.run([blood, "pkg", "fetch"], cwd=ROOT, check=False, stdout=subprocess.DEVNULL).returncode:
        raise SystemExit("Blood could not fetch the packages in package.lock")
    command = [blood, "build", "yamlkeep.cabi", "--emit", "cdylib", "-o", str(temporary)]
    if subprocess.run(command, cwd=ROOT, env=env, check=False).returncode:
        raise SystemExit("the Blood build failed")
    temporary.replace(out)
    return out


if __name__ == "__main__":
    print(build("--portable" in sys.argv))
