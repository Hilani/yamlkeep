"""Moves every container of every manifest to a new image tag.

python bump_images.py shop 1.26 k8s/*.yaml
"""

import sys

import yamlkeep


def containers(document):
    """All containers of a Deployment, StatefulSet, DaemonSet, Job or Pod."""
    spec = document.at("spec.template.spec", None) or document.at("spec", None)
    if isinstance(spec, yamlkeep.Map):
        for part in ("initContainers", "containers"):
            yield from spec.get(part) or []


def main():
    name, tag, *paths = sys.argv[1:]
    for path in paths:
        file = yamlkeep.load(path)
        for document in file.documents:
            for container in containers(document):
                image, _, _ = container["image"].rpartition(":")
                if image.rpartition("/")[2] == name:
                    container["image"] = f"{image}:{tag}"
        if file.changed:
            print(file.diff())
            file.save()


if __name__ == "__main__":
    main()
