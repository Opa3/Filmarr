"""The message of an event, in a language, with a link into Filmarr."""

from filmarr.core.notifications.catalog import Description, Language, Localized, spec_for
from filmarr.db.models.events import Event
from filmarr.integrations.notify.base import Group, Notification

TEST_PATH = "/settings/notifications"
TEST_TITLE = Localized(de="Testnachricht von Filmarr", en="Test message from Filmarr")
TEST_TEXT = Localized(
    de="Wenn du das liest, kommen Nachrichten von Filmarr über diesen Weg an.",
    en="If you can read this, messages from Filmarr arrive this way.",
)


def link_base(public_url: str) -> str:
    """Filmarr's own address for links, without a trailing slash. Empty: no links."""
    return public_url.strip().rstrip("/")


def full_link(base_url: str, path: str | None) -> str | None:
    if not base_url or not path:
        return None
    return f"{base_url}{path}"


def render(event: Event, *, language: Language, base_url: str) -> Notification | None:
    """The message of ``event``. ``None`` if its area does not report it."""
    spec = spec_for(event.event_type)
    if spec is None:
        return None
    if spec.describe is None:
        description: Description | None = Description(event.message or "")
    else:
        description = spec.describe(event, language)
    if description is None:
        return None
    path = description.link or spec.link
    return Notification(
        title=spec.title(language),
        message=description.message,
        group=description.group or spec.group,
        link=full_link(base_url, path),
        path=path,
        event_type=event.event_type,
        key=f"filmarr-event-{event.id}",
    )


def message_for_test(*, language: Language, base_url: str) -> Notification:
    """What "Verbindung testen" sends."""
    return Notification(
        title=TEST_TITLE(language),
        message=TEST_TEXT(language),
        group=Group.TEST,
        link=full_link(base_url, TEST_PATH),
        path=TEST_PATH,
    )
