"""Where a stored secret may go: only to the server it was entered for.

A form sends only what changed, so a new address alone would send the stored password or token
to whoever answers there. ``SettingsSection.secret_destinations`` names the fields that decide
where a secret goes. When one of them leads to another server, the secret has to be entered
again, for a connection test as for saving. The connections to the services
(``core/connections/store.py``) follow the same rule.
"""

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from filmarr.core.settings.base import SettingsSection

ENTER_AGAIN = "the address leads to another server, enter this again for it"


def same_server(before: object, after: object) -> bool:
    """Whether both values lead to the same server: scheme, host and port of an address, the
    path does not matter. Anything else (a host name, a port) has to be equal."""
    if before == after:
        return True
    server = _server(before)
    return server is not None and server == _server(after)


def moved_secrets(
    before: "SettingsSection", after: "SettingsSection", changes: Mapping[str, Any]
) -> dict[str, str]:
    """The stored secrets that ``changes`` would send to another server, with the reason.

    A secret that is part of the changes (new, or removed) is the choice of whoever changes
    the address. Without an address nothing is sent anywhere.
    """
    refused: dict[str, str] = {}
    for secret, fields in type(after).secret_destinations.items():
        if secret in changes or getattr(before, secret) is None:
            continue
        address, *rest = fields
        if not getattr(after, address):
            continue
        if not all(
            same_server(getattr(before, field), getattr(after, field)) for field in (address, *rest)
        ):
            refused[secret] = ENTER_AGAIN
    return refused


def with_offered_secrets(
    before: "SettingsSection", changes: Mapping[str, Any], offered: Mapping[str, Any]
) -> dict[str, Any]:
    """``changes`` taken over from another app, with the secrets that belong to them: whoever
    takes over the address of another server takes over what the other app has for it. A secret
    it has none for is removed, it was for the server before."""
    complete = dict(changes)
    for secret, fields in type(before).secret_destinations.items():
        if any(
            field in changes and not same_server(getattr(before, field), changes[field])
            for field in fields
        ):
            complete.setdefault(secret, offered.get(secret))
    return complete


# Only plain names and numbers: anything a client could read in another way (a user name, a
# backslash, a letter outside ASCII) counts as another server.
_ADDRESS = re.compile(
    r"(https?)://([a-z0-9._-]+|\[[0-9a-f:.]+\])(?::(\d+))?(?:[/?#]|$)", re.I | re.A
)


def _server(value: object) -> tuple[str, str, int] | None:
    """Scheme, host and port of an address."""
    found = _ADDRESS.match(value) if isinstance(value, str) else None
    if found is None:
        return None
    scheme, host, port = found.groups()
    scheme = scheme.lower()
    return scheme, host.lower(), int(port or {"http": 80, "https": 443}[scheme])
