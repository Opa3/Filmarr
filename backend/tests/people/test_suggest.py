"""Which accounts seem to belong together (``core/people/suggest.py``)."""

from filmarr.core.people.accounts import AccountRef, KnownAccount
from filmarr.core.people.suggest import Reason, suggest
from filmarr.db.models.people import AccountKind

MARA_JF = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
JONAS_JF = "b2c3d4e5f60718293a4b5c6d7e8f9001"


def seerr(
    key: str, name: str, *, jellyfin: str | None = None, email: str | None = None
) -> KnownAccount:
    return KnownAccount(AccountKind.SEERR, key, name, jellyfin_id=jellyfin, email=email)


def jellyfin(key: str, name: str, *, gone: bool = False) -> KnownAccount:
    return KnownAccount(AccountKind.JELLYFIN, key, name, gone=gone)


def login(key: str, *, email: str | None = None) -> KnownAccount:
    return KnownAccount(AccountKind.LOGIN, key, key, method="oidc", email=email)


def kinds(accounts: list[KnownAccount]) -> list[tuple[str, str]]:
    return [(account.kind.value, account.key) for account in accounts]


def test_seerr_names_the_jellyfin_account_and_keycloak_has_the_same_email() -> None:
    accounts = [
        login("mara", email="Mara@Example.test"),
        jellyfin(MARA_JF, "Mara"),
        seerr("7", "mara", jellyfin=MARA_JF, email="mara@example.test"),
        seerr("9", "Gast"),
    ]

    (found,) = suggest(accounts, {}, {})

    assert found.person_id is None
    assert found.name == "mara", "Seerr's name comes first"
    assert kinds(found.accounts) == [("seerr", "7"), ("jellyfin", MARA_JF), ("login", "mara")]
    assert found.reasons == [Reason.SEERR_JELLYFIN, Reason.EMAIL, Reason.NAME]


def test_a_login_with_the_name_of_a_jellyfin_account() -> None:
    (found,) = suggest([jellyfin(JONAS_JF, "Jonas"), login("jonas")], {}, {})

    assert kinds(found.accounts) == [("jellyfin", JONAS_JF), ("login", "jonas")]
    assert found.reasons == [Reason.NAME]


def test_a_gone_jellyfin_account_is_not_matched_by_name() -> None:
    assert suggest([jellyfin(JONAS_JF, "Jonas", gone=True), login("jonas")], {}, {}) == []


def test_a_new_account_is_suggested_for_the_person_it_belongs_to() -> None:
    accounts = [
        seerr("7", "mara", jellyfin=MARA_JF),
        jellyfin(MARA_JF, "Mara"),
        login("mara"),
    ]
    owners = {AccountRef(AccountKind.SEERR, "7"): 3, AccountRef(AccountKind.LOGIN, "mara"): 3}

    (found,) = suggest(accounts, owners, {3: "Mara Berg"})

    assert (found.person_id, found.name) == (3, "Mara Berg")
    assert kinds(found.accounts) == [("jellyfin", MARA_JF)]


def test_nothing_is_suggested_when_a_group_touches_two_people() -> None:
    accounts = [seerr("7", "mara", jellyfin=MARA_JF), jellyfin(MARA_JF, "Mara"), login("mara")]
    owners = {AccountRef(AccountKind.SEERR, "7"): 3, AccountRef(AccountKind.LOGIN, "mara"): 4}

    assert suggest(accounts, owners, {3: "Mara", 4: "Jonas"}) == []


def test_single_accounts_and_finished_people_bring_no_suggestion() -> None:
    accounts = [seerr("9", "Gast"), jellyfin(JONAS_JF, "Jonas"), login("admin")]
    owners = {AccountRef(AccountKind.JELLYFIN, JONAS_JF): 1}

    assert suggest(accounts, owners, {1: "Jonas"}) == []
