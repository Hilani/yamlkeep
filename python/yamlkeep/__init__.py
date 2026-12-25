"""Change one value in a YAML file and get a one-line diff.

    import yamlkeep

    file = yamlkeep.load("deployment.yaml")
    file["spec"]["replicas"] = 5
    file.save()

Every comment, quote, space and line break that you did not touch stays as it was.
"""

from ._document import Map, Seq, YamlDocument, YamlFile, dumps, load, loads
from ._path import parse_path
from ._version import __version__
from .errors import (
    AmbiguousError,
    EditError,
    EngineError,
    FileChangedError,
    LimitError,
    PathError,
    SaveError,
    StaleError,
    UnsupportedError,
    YamlKeepError,
    YamlSyntaxError,
)

__all__ = [
    "AmbiguousError",
    "EditError",
    "EngineError",
    "FileChangedError",
    "LimitError",
    "Map",
    "PathError",
    "SaveError",
    "Seq",
    "StaleError",
    "UnsupportedError",
    "YamlDocument",
    "YamlFile",
    "YamlKeepError",
    "YamlSyntaxError",
    "__version__",
    "dumps",
    "load",
    "loads",
    "parse_path",
]
