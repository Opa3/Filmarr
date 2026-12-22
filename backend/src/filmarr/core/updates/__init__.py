"""The hint that a new release of Filmarr is out (``docs/updates.md``)."""

from filmarr.core.updates.checker import (
    REPOSITORY,
    SERVICE,
    Release,
    UpdateChecker,
    UpdateReading,
    UpdateState,
    UpdateStatus,
    classify,
    image_name,
    parse_releases,
    parse_version,
)

__all__ = [
    "REPOSITORY",
    "SERVICE",
    "Release",
    "UpdateChecker",
    "UpdateReading",
    "UpdateState",
    "UpdateStatus",
    "classify",
    "image_name",
    "parse_releases",
    "parse_version",
]
