"""Gives PyPI the README with full links, because it does not know the files of the repository."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from hatchling.metadata.plugin.interface import MetadataHookInterface

HOME = "https://github.com/Hilani/yamlkeep/blob/main/"
RAW = "https://raw.githubusercontent.com/Hilani/yamlkeep/main/"


def with_full_links(text: str) -> str:
    text = re.sub(r'(src="|!\[[^\]]*\]\()(?!https?:)', rf"\g<1>{RAW}", text)
    text = re.sub(r"(?<!!)(\[[^\]]*\]\()(?!https?:|#)", rf"\g<1>{HOME}", text)
    # Only GitHub knows this kind of box.
    return text.replace("> [!WARNING]\n", "> **Warning**\n>\n")


class ReadmeHook(MetadataHookInterface):
    def update(self, metadata: dict[str, Any]) -> None:
        text = (Path(self.root) / "README.md").read_text(encoding="utf-8")
        metadata["readme"] = {"content-type": "text/markdown", "text": with_full_links(text)}
