"""The hint that a new release of Filmarr is out, and the way to have ``arr`` install it
(``docs/updates.md``)."""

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
from filmarr.core.updates.installer import (
    InstallerBusyError,
    InstallerUnavailableError,
    InstallJob,
    InstallJobState,
    InstallState,
    InstallStep,
    UpdateInstaller,
)

__all__ = [
    "REPOSITORY",
    "SERVICE",
    "InstallJob",
    "InstallJobState",
    "InstallState",
    "InstallStep",
    "InstallerBusyError",
    "InstallerUnavailableError",
    "Release",
    "UpdateChecker",
    "UpdateInstaller",
    "UpdateReading",
    "UpdateState",
    "UpdateStatus",
    "classify",
    "image_name",
    "parse_releases",
    "parse_version",
]
