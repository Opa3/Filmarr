"""The agent for several people (FP-22, core/hermes/caller.py): who wrote decides for whom
Filmarr acts, and anyone it does not know gets a clear no."""

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from filmarr.core.hermes import HermesTools, ToolError
from filmarr.core.hermes.caller import hashed
from filmarr.core.hermes.follow import FOLLOW_EVENT
from filmarr.core.hermes.tools import TOOLS
from filmarr.core.people.accounts import AccountRef
from filmarr.core.people.store import save_person
from filmarr.db.models.events import Event
from filmarr.db.models.people import AccountKind, HermesAccess
from tests.hermes.support import ACCOUNT, OTHER, FakeServices, created, movie, request
from tests.integrations.portal.fake_seerr import FakeSeerr, fixture, refused

WUESTENPLANET = 841
DUNE_2 = 693134
ALEX_SEERR = 1
ALEX = "@alex:example.org"
ANNA = "@anna:example.org"
BEN = "@ben:example.org"
CLARA = "@clara:example.org"


@pytest.fixture
def seerr() -> FakeSeerr:
    fake = FakeSeerr()
    fake.on("GET", "/search", fixture("search"))
    return fake


@pytest.fixture
async def tools(app: FastAPI, seerr: FakeSeerr) -> HermesTools:
    """Alex may do everything, Anna and Clara may request (Clara has no Seerr account), Ben
    may do nothing. The agent tells them apart."""
    seerr_id = AccountKind.SEERR
    chat = AccountKind.CHAT
    async with app.state.session_factory() as session:
        for name, access, accounts in (
            ("Alex", HermesAccess.ADMIN, [(seerr_id, str(ALEX_SEERR)), (chat, ALEX)]),
            ("Anna", HermesAccess.REQUEST, [(seerr_id, str(OTHER)), (chat, ANNA)]),
            ("Ben", HermesAccess.NONE, [(chat, BEN)]),
            ("Clara", HermesAccess.REQUEST, [(chat, CLARA)]),
        ):
            await save_person(
                session,
                person=None,
                name=name,
                hermes=access,
                accounts=[AccountRef(kind, key) for kind, key in accounts],
            )
        await session.commit()
    await app.state.settings_store.update("hermes", {"seerr_user_id": ACCOUNT, "people": True})
    return HermesTools(
        session_factory=app.state.session_factory,
        settings_store=app.state.settings_store,
        services=lambda: FakeServices(seerr=seerr),
    )


async def _events(app: FastAPI, *, prefix: str = "action.") -> list[Event]:
    async with app.state.session_factory() as session:
        found = await session.scalars(
            select(Event).where(Event.event_type.startswith(prefix)).order_by(Event.id)
        )
        return list(found)


def _asked(seerr: FakeSeerr) -> list[str]:
    return [call for call in seerr.asked if not call.startswith("GET /status")]


# ------------------------------------------------------------------------------ who writes


async def test_every_tool_asks_who_wrote_while_people_are_told_apart(
    app: FastAPI, tools: HermesTools
) -> None:
    search = next(spec for spec in TOOLS if spec.name == "search_media")

    told_apart = tools.input_schema(search)
    await app.state.settings_store.update("hermes", {"people": False})
    as_before = tools.input_schema(search)

    assert told_apart["required"] == ["person", "query"]
    assert next(iter(told_apart["properties"])) == "person"
    assert "sender" in told_apart["properties"]["person"]["description"]
    assert as_before == search.input_schema
    assert "person" not in as_before["properties"]


@pytest.mark.parametrize(
    ("person", "sentence"),
    [
        (
            None,
            "Filmarr muss wissen, wer schreibt: gib bei jedem Aufruf in person die Kennung des "
            "Absenders im Chat an.",
        ),
        (
            "  ",
            "Filmarr muss wissen, wer schreibt: gib bei jedem Aufruf in person die Kennung des "
            "Absenders im Chat an.",
        ),
        (
            "@fremd:example.org",
            "@fremd:example.org ist in Filmarr keiner Person zugeordnet, deshalb geht über den "
            "Agenten nichts. Ein Admin trägt den Namen im Chat unter Einstellungen → Personen ein.",
        ),
        (BEN, "Ben darf über den Agenten nichts tun (Einstellungen → Personen)."),
    ],
)
async def test_whoever_filmarr_does_not_know_gets_a_no_and_nothing_happens(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr, person: str | None, sentence: str
) -> None:
    arguments: dict[str, object] = {"kind": "movie", "tmdb_id": WUESTENPLANET}
    if person is not None:
        arguments["person"] = person

    with pytest.raises(ToolError) as caught:
        await tools.call("request_media", arguments)

    assert str(caught.value) == sentence
    assert _asked(seerr) == []
    assert await _events(app) == []


async def test_the_name_in_the_chat_is_found_in_any_case_and_hidden(
    tools: HermesTools, seerr: FakeSeerr
) -> None:
    for person in ("@Anna:Example.org", hashed(ANNA)):
        answer = await tools.call("search_media", {"query": "Dune", "person": person})
        assert answer["results"]


async def test_without_telling_people_apart_a_named_sender_changes_nothing(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr
) -> None:
    await app.state.settings_store.update("hermes", {"people": False})
    seerr.on("GET", f"/movie/{WUESTENPLANET}", fixture("movie_unknown_to_seerr"))
    seerr.on("POST", "/request", created(45))
    seerr.on("GET", "/request/45", request("request_movie", 45, by=ACCOUNT, status=2))

    answer = await tools.call(
        "request_media", {"kind": "movie", "tmdb_id": WUESTENPLANET, "person": BEN}
    )

    assert answer["result"] == "requested"
    assert seerr.called("POST", "/request")[0].body["userId"] == ACCOUNT


# --------------------------------------------------------------------------------- request


async def test_a_person_who_requests_asks_in_seerr_as_themselves(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr
) -> None:
    seerr.on("GET", f"/movie/{WUESTENPLANET}", fixture("movie_unknown_to_seerr"))
    seerr.on("POST", "/request", created(45))
    seerr.on("GET", "/request/45", request("request_movie", 45, by=OTHER, status=1))

    answer = await tools.call(
        "request_media", {"kind": "movie", "tmdb_id": WUESTENPLANET, "person": ANNA}
    )

    post = seerr.called("POST", "/request")[0]
    assert post.acting_user == str(OTHER)  # Seerr counts Anna's rights and quota
    assert "userId" not in post.body
    assert seerr.called("POST", "/request/45/approve") == []
    assert answer["result"] == "requested"
    assert answer["request"]["status"] == "pending"
    assert answer["text"] == (
        "„Der Wüstenplanet“ (Film, 1984) ist angefragt und wartet in Seerr auf eine Freigabe. "
        "Danach sucht Radarr danach."
    )
    [event] = await _events(app)
    assert event.message == "Hermes hat für Anna „Der Wüstenplanet“ (Film) in Seerr angefragt"
    assert event.data["person"] == "Anna"
    assert event.data["seerr_user_id"] == OTHER
    # The reports go to the agent's one room, which is not Anna's: nothing is followed.
    assert "followed" not in answer
    assert await _events(app, prefix=FOLLOW_EVENT) == []


async def test_an_admin_requests_under_their_own_account_approved_at_once(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr
) -> None:
    seerr.on("GET", f"/movie/{WUESTENPLANET}", fixture("movie_unknown_to_seerr"))
    seerr.on("POST", "/request", created(45))
    seerr.on("GET", "/request/45", request("request_movie", 45, by=ALEX_SEERR, status=2))

    answer = await tools.call(
        "request_media", {"kind": "movie", "tmdb_id": WUESTENPLANET, "person": ALEX}
    )

    post = seerr.called("POST", "/request")[0]
    assert post.body["userId"] == ALEX_SEERR
    assert post.acting_user is None
    assert answer["text"].endswith("ist angefragt und freigegeben. Radarr sucht jetzt danach.")
    assert answer["followed"] is True
    assert len(await _events(app, prefix=FOLLOW_EVENT)) == 1


async def test_a_person_without_a_seerr_account_cannot_request(
    tools: HermesTools, seerr: FakeSeerr
) -> None:
    with pytest.raises(ToolError) as caught:
        await tools.call(
            "request_media", {"kind": "movie", "tmdb_id": WUESTENPLANET, "person": CLARA}
        )

    assert str(caught.value) == (
        "Clara hat in Filmarr kein Seerr-Konto (Einstellungen → Personen), deshalb geht "
        "anfragen nicht."
    )
    assert seerr.called("POST", "/request") == []


async def test_when_seerr_says_no_the_answer_names_the_person(
    tools: HermesTools, seerr: FakeSeerr
) -> None:
    seerr.on("GET", f"/movie/{WUESTENPLANET}", fixture("movie_unknown_to_seerr"))
    seerr.on("POST", "/request", refused(403, "Movie Quota exceeded."))

    with pytest.raises(ToolError) as caught:
        await tools.call(
            "request_media", {"kind": "movie", "tmdb_id": WUESTENPLANET, "person": ANNA}
        )

    assert str(caught.value) == "Das Seerr-Konto von Anna hat sein Kontingent erreicht."


# ---------------------------------------------------------------------------------- cancel


@pytest.mark.parametrize(
    ("person", "by", "cancelled"),
    [
        (ANNA, OTHER, True),
        (ANNA, ACCOUNT, False),
        (ANNA, ALEX_SEERR, False),
        (ALEX, ALEX_SEERR, True),
        # What the agent asked for before it told people apart is the admins' to cancel.
        (ALEX, ACCOUNT, True),
        (ALEX, OTHER, False),
    ],
)
async def test_everyone_cancels_only_their_own_requests(
    tools: HermesTools, seerr: FakeSeerr, person: str, by: int, cancelled: bool
) -> None:
    seerr.on("GET", "/request/44", request("request_movie", 44, by=by, status=2, media=3))
    seerr.on("GET", f"/movie/{DUNE_2}", movie(DUNE_2, "Dune: Part Two", status=3))
    seerr.on("DELETE", "/request/44", status=204)

    if cancelled:
        answer = await tools.call("cancel_request", {"request_id": 44, "person": person})
        assert answer["result"] == "cancelled"
        assert len(seerr.called("DELETE", "/request/44")) == 1
        return
    with pytest.raises(ToolError) as caught:
        await tools.call("cancel_request", {"request_id": 44, "person": person})
    assert str(caught.value) == (
        "Die Anfrage 44 hat jemand anderes gestellt, die bricht der Agent nicht ab."
    )
    assert seerr.called("DELETE", "/request/44") == []


@pytest.mark.parametrize(("person", "cancelled"), [(ALEX, True), (CLARA, False)])
async def test_with_interventions_allowed_an_admin_cancels_any_open_request(
    app: FastAPI, tools: HermesTools, seerr: FakeSeerr, person: str, cancelled: bool
) -> None:
    await app.state.settings_store.update("hermes", {"decisions": True})
    seerr.on("GET", "/request/44", request("request_movie", 44, by=OTHER, status=2, media=3))
    seerr.on("GET", f"/movie/{DUNE_2}", movie(DUNE_2, "Dune: Part Two", status=3))
    seerr.on("DELETE", "/request/44", status=204)

    if cancelled:
        answer = await tools.call("cancel_request", {"request_id": 44, "person": person})
        assert answer["result"] == "cancelled"
        [event] = await _events(app)
        assert event.data["person"] == "Alex"
        return
    with pytest.raises(ToolError, match="hat jemand anderes gestellt"):
        await tools.call("cancel_request", {"request_id": 44, "person": person})
    assert seerr.called("DELETE", "/request/44") == []
