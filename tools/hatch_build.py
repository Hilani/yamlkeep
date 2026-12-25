"""Builds the engine for a wheel, and tags the wheel for this platform and any Python 3.

Adapted from bpypdf (BSD-3-Clause), see THIRD_PARTY.md.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import sysconfig
from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface):  # type: ignore[type-arg]
    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        sys.path.insert(0, str(Path(self.root, "tools")))
        from build import SUFFIX, build

        # YAMLKEEP_PREBUILT=1 packs the library that is there, for example one built in another step.
        library = Path(self.root, "python", "yamlkeep", f"libyamlkeep.{SUFFIX}")
        if not (os.environ.get("YAMLKEEP_PREBUILT") and library.exists()):
            # An editable install is for this machine, so it may use everything the processor has.
            library = build(portable=version != "editable")
        build_data["tag"] = f"py3-none-{platform_of(library)}"
        build_data["pure_python"] = False
        build_data["artifacts"].append(f"python/yamlkeep/{library.name}")


def platform_of(library: Path) -> str:
    """The oldest system that the library runs on, as a wheel tag."""
    platform = sysconfig.get_platform().replace("-", "_").replace(".", "_")
    if platform.startswith("linux_"):
        # The library uses nothing but glibc, so the newest symbol version it asks for decides.
        needed = max(int(v) for v in re.findall(rb"GLIBC_2\.(\d+)", library.read_bytes()))
        return f"manylinux_2_{needed}_{platform.removeprefix('linux_')}"
    if platform.startswith("macosx_"):
        shown = subprocess.run(["otool", "-l", str(library)], capture_output=True, text=True, check=True).stdout
        found = re.search(r"minos (\d+)", shown)
        if not found:
            raise SystemExit("cannot tell which macOS the library needs")
        return f"macosx_{found[1]}_0_arm64"
    return platform
