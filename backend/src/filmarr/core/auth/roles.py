"""Which role a Keycloak account gets.

The settings section ``roles`` maps groups and Keycloak roles to roles of Filmarr. An account
that matches a mapping to admin is admin, one that matches only mappings to reader is a reader
(the order of the mappings plays no part). An account that matches none does not get in.
"""

import json
from collections.abc import Iterable

from filmarr.core.roles import Role
from filmarr.core.settings.sections.auth import RoleSource, RolesSettings

SESSION_GROUPS_MAX_BYTES = 1500
"""Groups kept in the session cookie. Browsers take about 4 KB per cookie; the session is
encrypted and base64 encoded, so the groups get a bit more than a third of that."""

SESSION_ROLES_MAX_BYTES = 600
"""Keycloak roles kept in the session, besides the groups."""


def keycloak_role(
    groups: tuple[str, ...] | None, idp_roles: tuple[str, ...] | None, roles: RolesSettings
) -> Role | None:
    """The role of a Keycloak account under the current mappings, ``None``: it does not get in."""
    member_of = set(groups or ())
    holds = set(idp_roles or ())
    matched = {
        mapping.role
        for mapping in roles.mappings
        if mapping.value in (member_of if mapping.source is RoleSource.GROUP else holds)
    }
    for role in (Role.ADMIN, Role.READER):
        if role in matched:
            return role
    return None


def relevant_names(roles: RolesSettings) -> tuple[set[str], set[str]]:
    """Groups and Keycloak roles that the current mappings look at."""
    groups = {m.value for m in roles.mappings if m.source is RoleSource.GROUP}
    idp_roles = {m.value for m in roles.mappings if m.source is RoleSource.ROLE}
    return groups, idp_roles


def names_for_session(
    names: Iterable[str], relevant: set[str], *, max_bytes: int = SESSION_GROUPS_MAX_BYTES
) -> tuple[str, ...]:
    """Groups or Keycloak roles to keep in the session, so the role can be worked out on every
    request.

    Names the current mappings look at come first. Others are kept as long as they fit, so a
    mapping added later takes effect without a new login in most cases.
    """
    names = list(names)
    ordered = [name for name in names if name in relevant]
    ordered += sorted(name for name in set(names) if name not in relevant)
    kept: list[str] = []
    for name in dict.fromkeys(ordered):
        if len(json.dumps([*kept, name])) > max_bytes:
            continue
        kept.append(name)
    return tuple(kept)
