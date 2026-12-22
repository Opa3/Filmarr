import json

import pytest

from filmarr.core.auth import Role
from filmarr.core.auth.roles import (
    SESSION_GROUPS_MAX_BYTES,
    keycloak_role,
    names_for_session,
    relevant_names,
)
from filmarr.core.settings.sections.auth import RoleMapping, RoleSource, RolesSettings


def roles(*mappings: tuple[str, str]) -> RolesSettings:
    return RolesSettings(
        mappings=tuple(
            RoleMapping(source=RoleSource(source), value=value) for source, value in mappings
        )
    )


@pytest.mark.parametrize(
    ("mappings", "groups", "idp_roles", "role"),
    [
        # Without any mapping nobody gets in via Keycloak.
        ((), ("family",), ("offline_access",), None),
        ((), (), (), None),
        # A group, as in "Admin-Filmarr".
        ((("group", "filmarr-admins"),), ("family", "filmarr-admins"), (), Role.ADMIN),
        ((("group", "filmarr-admins"),), ("family",), (), None),
        # A group is not a role and the other way round.
        ((("group", "filmarr-admins"),), (), ("filmarr-admins",), None),
        ((("role", "filmarr-admin"),), ("filmarr-admin",), (), None),
        # A realm role or a role of the client.
        ((("role", "filmarr-admin"),), (), ("filmarr-admin", "offline_access"), Role.ADMIN),
        # Either of several mappings is enough.
        ((("group", "admins"), ("role", "filmarr-admin")), (), ("filmarr-admin",), Role.ADMIN),
        ((("group", "admins"), ("role", "filmarr-admin")), ("admins",), (), Role.ADMIN),
        # Subgroups by their path, as Keycloak sends them without the leading slash.
        ((("group", "/home/admins"),), ("home/admins",), (), Role.ADMIN),
        ((("group", "home/admins"),), ("admins",), (), None),
    ],
)
def test_role_for_groups_and_keycloak_roles(
    mappings: tuple[tuple[str, str], ...],
    groups: tuple[str, ...],
    idp_roles: tuple[str, ...],
    role: Role | None,
) -> None:
    assert keycloak_role(groups, idp_roles, roles(*mappings)) is role


def test_a_login_without_groups_or_roles_matches_nothing() -> None:
    assert keycloak_role(None, None, roles(("group", "admins"))) is None


def test_names_are_compared_exactly() -> None:
    settings = roles(("group", "Admins"))

    assert keycloak_role(("admins",), (), settings) is None
    assert keycloak_role(("Admins",), (), settings) is Role.ADMIN


@pytest.mark.parametrize("admin_first", [True, False])
def test_admin_wins_over_reader_whatever_the_order(admin_first: bool) -> None:
    rows = [
        RoleMapping(source=RoleSource.GROUP, value="family", role=Role.READER),
        RoleMapping(source=RoleSource.ROLE, value="filmarr-admin", role=Role.ADMIN),
    ]
    settings = RolesSettings(mappings=tuple(reversed(rows) if admin_first else rows))

    assert keycloak_role(("family",), ("filmarr-admin",), settings) is Role.ADMIN
    assert keycloak_role(("family",), (), settings) is Role.READER
    assert keycloak_role((), ("filmarr-admin",), settings) is Role.ADMIN


def test_a_name_cannot_be_mapped_twice() -> None:
    with pytest.raises(ValueError, match="mapped twice"):
        roles(("group", "admins"), ("group", "/admins"))

    # The same name as a group and as a role are two different things.
    assert len(roles(("group", "admins"), ("role", "admins")).mappings) == 2


@pytest.mark.parametrize("value", ["", "   ", "/", " // "])
def test_a_mapping_needs_a_name(value: str) -> None:
    with pytest.raises(ValueError, match="group or role"):
        RoleMapping(value=value)


def test_relevant_names_are_split_by_kind() -> None:
    settings = roles(("group", "admins"), ("role", "filmarr-admin"), ("group", "home/admins"))

    assert relevant_names(settings) == ({"admins", "home/admins"}, {"filmarr-admin"})


def test_session_keeps_the_names_that_matter_first() -> None:
    many = tuple(f"group-{index:04d}-{'x' * 40}" for index in range(100))

    kept = names_for_session((*many, "filmarr", "admins", "admins"), {"admins", "filmarr"})

    assert kept[:2] == ("filmarr", "admins")
    assert len(json.dumps(kept)) <= SESSION_GROUPS_MAX_BYTES
    assert len(kept) > 2
    assert names_for_session(("b", "a"), set()) == ("a", "b")


def test_session_names_respect_a_smaller_budget() -> None:
    kept = names_for_session(
        ("important", *(f"role-{index}" for index in range(50))), {"important"}, max_bytes=60
    )

    assert kept[0] == "important"
    assert len(json.dumps(kept)) <= 60
