"""Downloads the files that the tests use but the repository does not hold, into tests/corpus.

    python tools/get_corpus.py

Every source is pinned to one commit. Only YAML files and licences are kept.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "tests" / "corpus"

# Name, repository, commit, licence, what is in it.
SOURCES = [
    ("yaml-test-suite", "yaml/yaml-test-suite", "6e6c296ae9c9d2d5c4134b4b64d01b29ac19ff6f", "MIT", "official YAML tests"),
    ("kubernetes", "kubernetes/examples", "22934a040acbb0c0aa103023ccbd871507bf17f6", "Apache-2.0", "Kubernetes manifests"),
    (
        "helm",
        "prometheus-community/helm-charts",
        "4e4eb6493b92fd317a782f8418bca812664ab2a6",
        "Apache-2.0",
        "Helm values and charts",
    ),
    ("actions", "actions/starter-workflows", "e3c451d60f119b71caebf13c98ac45da6e15b4b7", "MIT", "GitHub Actions workflows"),
    ("compose", "docker/awesome-compose", "2fee7d3e736cd8a6576bdbc8ac8b85508b5f5959", "CC0-1.0", "docker-compose files"),
    ("dbt", "dbt-labs/dbt-utils", "f8d1f7c4198562477573c7017bc7818923dd1dd9", "Apache-2.0", "dbt projects and schemas"),
    ("openapi", "OAI/learn.openapis.org", "e2a7747e4483544babff9210c1ac98e8ff667fae", "CC-BY-4.0", "OpenAPI descriptions"),
    ("ansible", "geerlingguy/ansible-for-devops", "86e1bf80098239cd995d54217585e8d61117d2e7", "MIT", "Ansible playbooks"),
]


def fetch(name: str, repository: str, commit: str) -> int:
    target = CORPUS / name
    mark = target / ".commit"
    if mark.exists() and mark.read_text() == commit:
        return -1
    shutil.rmtree(target, ignore_errors=True)
    with tempfile.TemporaryDirectory() as folder:
        for command in (
            ["init", "-q"],
            ["fetch", "-q", "--depth", "1", f"https://github.com/{repository}", commit],
            ["checkout", "-q", "FETCH_HEAD"],
        ):
            subprocess.run(["git", "-c", "core.autocrlf=false", *command], cwd=folder, check=True)
        count = 0
        for source in sorted(Path(folder).rglob("*")):
            keep = source.suffix in (".yaml", ".yml") or source.name.startswith("LICENSE")
            keep = keep or (name == "yaml-test-suite" and source.name in ("===", "error", "test.event"))
            if source.is_symlink() or not source.is_file() or not keep or ".git" in source.relative_to(folder).parts[:1]:
                continue
            if name == "yaml-test-suite" and source.relative_to(folder).parts[0] in ("name", "tags"):
                continue  # the same tests under other names
            goal = target / source.relative_to(folder)
            goal.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, goal)
            count += 1
    mark.write_text(commit)
    return count


def main() -> None:
    for name, repository, commit, licence, what in SOURCES:
        count = fetch(name, repository, commit)
        print(f"{name:16} {repository} at {commit[:10]} ({licence}): {what}, {'already here' if count < 0 else f'{count} files'}")


if __name__ == "__main__":
    sys.exit(main())
