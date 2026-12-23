import pytest

from filmarr.core.auth import AuthMethod, Principal, Role, TokenCodec
from filmarr.core.auth.tokens import (
    OIDC_FLOW_LIFETIME_SECONDS,
    OIDC_SESSION_MAX_SECONDS,
    SESSION_LIFETIME_SECONDS,
    SESSION_RENEW_AFTER_SECONDS,
    OidcFlow,
)

MARA = Principal(
    name="mara",
    method=AuthMethod.OIDC,
    role=Role.ADMIN,
    groups=("filmarr-admins", "family"),
    idp_roles=("offline_access",),
)
ADMIN = Principal(name="admin", method=AuthMethod.LOCAL, role=Role.ADMIN)


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def codec(clock: Clock) -> TokenCodec:
    return TokenCodec(TokenCodec.generate_key(), clock=clock)


@pytest.mark.parametrize("principal", [MARA, ADMIN])
def test_session_round_trip(codec: TokenCodec, principal: Principal) -> None:
    session = codec.issue_session(principal)

    decoded = codec.decode_session(codec.encode_session(session))

    assert decoded == session
    assert len(session.csrf_token) >= 32


def test_session_expires_after_its_lifetime(codec: TokenCodec, clock: Clock) -> None:
    token = codec.encode_session(codec.issue_session(ADMIN))

    clock.now += SESSION_LIFETIME_SECONDS - 1
    assert codec.decode_session(token) is not None
    clock.now += 2
    assert codec.decode_session(token) is None


def _used_every_day(codec: TokenCodec, clock: Clock, principal: Principal, days: int) -> bool:
    """Log in once, then come back daily and renew the cookie. Still logged in at the end?"""
    session = codec.issue_session(principal)
    for _ in range(days):
        clock.now += SESSION_RENEW_AFTER_SECONDS
        read = codec.decode_session(codec.encode_session(session))
        if read is None:
            return False
        session = codec.issue_session(
            read.principal, csrf_token=read.csrf_token, signed_in_at=read.signed_in_at
        )
    return True


def test_keycloak_login_ends_although_it_is_used(codec: TokenCodec, clock: Clock) -> None:
    days = OIDC_SESSION_MAX_SECONDS // SESSION_RENEW_AFTER_SECONDS

    assert _used_every_day(codec, clock, MARA, days - 1)
    assert not _used_every_day(codec, clock, MARA, days)


def test_local_login_stays_while_it_is_used(codec: TokenCodec, clock: Clock) -> None:
    assert _used_every_day(codec, clock, ADMIN, 90)


def test_renewal_is_due_after_a_day(codec: TokenCodec, clock: Clock) -> None:
    session = codec.issue_session(MARA)

    assert not session.needs_renewal(clock.now + SESSION_RENEW_AFTER_SECONDS - 1)
    assert session.needs_renewal(clock.now + SESSION_RENEW_AFTER_SECONDS)


def test_another_key_or_tampering_is_refused(codec: TokenCodec, clock: Clock) -> None:
    token = codec.encode_session(codec.issue_session(MARA))
    other = TokenCodec(TokenCodec.generate_key(), clock=clock)

    assert other.decode_session(token) is None
    assert codec.decode_session(token[:-4] + "AAAA") is None
    assert codec.decode_session("not a token") is None


def test_flow_token_is_not_a_session_and_the_other_way_round(codec: TokenCodec) -> None:
    flow = OidcFlow(state="s", nonce="n", code_verifier="v", next_path="/system")
    flow_token = codec.encode_oidc_flow(flow)
    session_token = codec.encode_session(codec.issue_session(MARA))

    assert codec.decode_session(flow_token) is None
    assert codec.decode_oidc_flow(session_token) is None
    assert codec.decode_oidc_flow(flow_token) == flow


def test_flow_token_lives_only_minutes(codec: TokenCodec, clock: Clock) -> None:
    token = codec.encode_oidc_flow(OidcFlow(state="s", nonce="n", code_verifier="v", next_path="/"))

    clock.now += OIDC_FLOW_LIFETIME_SECONDS + 1

    assert codec.decode_oidc_flow(token) is None


def test_no_sessions_for_the_api_key(codec: TokenCodec) -> None:
    with pytest.raises(ValueError, match="no sessions"):
        codec.issue_session(Principal(name="api", method=AuthMethod.API_KEY, role=Role.ADMIN))


def test_session_keeps_groups_and_keycloak_roles(codec: TokenCodec) -> None:
    decoded = codec.decode_session(codec.encode_session(codec.issue_session(MARA)))

    assert decoded is not None
    assert decoded.principal.role is Role.ADMIN
    assert decoded.principal.groups == ("filmarr-admins", "family")
    assert decoded.principal.idp_roles == ("offline_access",)


def test_a_local_session_carries_no_groups(codec: TokenCodec) -> None:
    decoded = codec.decode_session(codec.encode_session(codec.issue_session(ADMIN)))

    assert decoded is not None
    assert decoded.principal.groups is None
    assert decoded.principal.idp_roles is None


@pytest.mark.parametrize(
    "payload",
    [
        # A role this version does not know (a session from a newer version).
        {"typ": "session", "sub": "mara", "m": "oidc", "r": "owner", "csrf": "x" * 32, "iat": 1},
        # A way to log in that never gets a session.
        {"typ": "session", "sub": "api", "m": "api_key", "r": "admin", "csrf": "x" * 32, "iat": 1},
        {"typ": "session", "sub": "mara", "m": "magic", "r": "admin", "csrf": "x" * 32, "iat": 1},
        # Incomplete.
        {"typ": "session", "sub": "mara", "m": "oidc", "csrf": "x" * 32, "iat": 1},
        {"typ": "session", "sub": "mara", "m": "oidc", "r": "admin", "iat": 1},
    ],
)
def test_a_session_that_does_not_fit_this_version_is_refused(
    codec: TokenCodec, payload: dict[str, object]
) -> None:
    assert codec.decode_session(codec._encode(payload)) is None
