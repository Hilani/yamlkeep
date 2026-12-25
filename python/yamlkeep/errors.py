"""The errors that yamlkeep raises. All of them are `YamlKeepError`."""

from __future__ import annotations

__all__ = [
    "AmbiguousError",
    "EditError",
    "EngineError",
    "FileChangedError",
    "LimitError",
    "PathError",
    "SaveError",
    "StaleError",
    "UnsupportedError",
    "YamlKeepError",
    "YamlSyntaxError",
]


class YamlKeepError(Exception):
    """Base of all errors. `line` and `column` count from 1 and are None when no place is to blame."""

    def __init__(self, message: str, line: int | None = None, column: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.line = line
        self.column = column

    def __str__(self) -> str:
        return f"line {self.line}, column {self.column}: {self.message}" if self.line else self.message


class YamlSyntaxError(YamlKeepError, ValueError):
    """The text is not valid YAML, or not UTF-8."""


class LimitError(YamlKeepError, ValueError):
    """The text is larger or deeper than a limit, or its aliases expand to too much."""


class PathError(YamlKeepError, LookupError):
    """The path does not lead to a value."""


class AmbiguousError(YamlKeepError, ValueError):
    """The request has more than one meaning: a key that is there twice, or a value that comes
    through an alias or a merge key. Nothing was changed."""


class UnsupportedError(YamlKeepError, ValueError):
    """A valid request that yamlkeep does not do. Nothing was changed."""


class EditError(YamlKeepError, ValueError):
    """The request makes no sense for this value, such as adding to a list that is not one."""


class StaleError(YamlKeepError):
    """The value that this `Map` or `Seq` stood for was deleted or replaced."""


class SaveError(YamlKeepError, OSError):
    """The file was not saved, and is as it was before."""


class FileChangedError(SaveError):
    """Somebody else changed the file after it was loaded."""


class EngineError(YamlKeepError, RuntimeError):
    """A bug in yamlkeep that stopped itself in time. Please report it."""
