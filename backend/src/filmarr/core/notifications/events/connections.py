"""A service went down or is back (written by the check of the connections, FP-04,
``core/connections/state.py``).

The history holds the German sentence. The English one is built from ``data``: the kind of the
service and the state the check found, with the name of the connection if the event carries
one.
"""

from filmarr.core.connections.kinds import kind_info
from filmarr.core.notifications.catalog import Description, EventSpec, Language, Localized
from filmarr.db.models.connections import ConnectionState
from filmarr.db.models.events import Event
from filmarr.integrations.base import ServiceKind
from filmarr.integrations.notify.base import Group

LINK = "/settings/connections"


def _service(event: Event) -> str | None:
    name = event.data.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    kind = event.data.get("kind")
    return kind_info(ServiceKind(kind)).label if kind in set(ServiceKind) else None


def _down(event: Event, language: Language) -> Description:
    service = _service(event)
    if language is Language.DE or service is None:
        return Description(event.message or "")
    if event.data.get("state") == ConnectionState.AUTH_FAILED:
        return Description(f"{service} does not let Filmarr in")
    return Description(f"{service} is not reachable")


def _up(event: Event, language: Language) -> Description:
    service = _service(event)
    if language is Language.DE or service is None:
        return Description(event.message or "")
    return Description(f"{service} is reachable again")


EVENTS = (
    EventSpec(
        "connection.down",
        Group.SERVICE,
        Localized(de="Dienst ausgefallen", en="Service down"),
        link=LINK,
        describe=_down,
    ),
    EventSpec(
        "connection.up",
        Group.SERVICE,
        Localized(de="Dienst wieder da", en="Service back"),
        link=LINK,
        describe=_up,
    ),
)
