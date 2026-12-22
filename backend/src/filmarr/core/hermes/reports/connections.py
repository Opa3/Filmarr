"""Reports about the services: one went down or is back (FP-04, ``connection.down``/``.up``).

Sent whatever titles the agent follows: when Radarr is down, nothing the agent asked for moves.
"""

from filmarr.core.connections.kinds import kind_info
from filmarr.core.hermes.base import compact
from filmarr.core.hermes.reports import Report, ReportContext, ReportSpec
from filmarr.db.models.connections import ConnectionState
from filmarr.integrations.base import ServiceKind

SERVICE = "service"
LINK = "/settings/connections"


def _service(context: ReportContext) -> tuple[str, str | None]:
    """Name of the service, and its kind if the event names one."""
    data = context.event.data
    kind = data.get("kind")
    kind = kind if kind in set(ServiceKind) else None
    name = data.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip(), kind
    return (kind_info(ServiceKind(kind)).label if kind else "?"), kind


async def _changed(context: ReportContext) -> Report | None:
    name, kind = _service(context)
    data = context.event.data
    down = context.event.event_type == "connection.down"
    if not down:
        key = "report.service_up"
    elif data.get("state") == ConnectionState.AUTH_FAILED:
        key = "report.service_auth_failed"
    else:
        key = "report.service_down"
    error = data.get("error")
    return context.report(
        SERVICE,
        context.say(key, service=name),
        service=compact(
            {
                "kind": kind,
                "name": name,
                "state": data.get("state") or ("down" if down else "ok"),
                "problem": error if down and isinstance(error, str) and error else None,
            }
        ),
        link=context.link(LINK),
    )


REPORTS = (ReportSpec(("connection.down", "connection.up"), _changed, followed_only=False),)
