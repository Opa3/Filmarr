"""What every tool of the chat agent shares: how it is described, how it fails, what it
reaches."""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

from filmarr.core.connections.store import UnreadableCredentialsError
from filmarr.integrations.managers.base import MovieManager, SeriesManager
from filmarr.integrations.mediaserver.base import MediaServer
from filmarr.integrations.portal.base import RequestPortal


class ToolError(Exception):
    """A tool cannot do what was asked. The message is a sentence for the agent to pass on."""


class Args(BaseModel):
    """Arguments of a tool: unknown ones are refused, so a typo does not go unnoticed."""

    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    title: str
    description: str
    arguments: type[BaseModel]
    read_only: bool
    destructive: bool = False
    """Takes something away that cannot be brought back (a download, a title)."""
    switch: Literal["decisions", "deletions"] | None = None
    """Served only while this switch of the settings (``hermes``) is on."""

    @property
    def input_schema(self) -> dict[str, Any]:
        return self.arguments.model_json_schema()


class Services(Protocol):
    """The services the tools talk to, opened for one call and closed again.

    ``filmarr.connections.Connections`` is one. Opening raises ``LookupError`` (there:
    ``NoConnectionError``) when Filmarr has no active connection of that kind.
    """

    def seerr(self) -> AbstractAsyncContextManager[RequestPortal]: ...

    def radarr(self) -> AbstractAsyncContextManager[MovieManager]: ...

    def sonarr(self) -> AbstractAsyncContextManager[SeriesManager]: ...

    def jellyfin(self) -> AbstractAsyncContextManager[MediaServer]: ...


@asynccontextmanager
async def optional[T](opened: AbstractAsyncContextManager[T]) -> AsyncIterator[T | None]:
    """The adapter, or ``None`` if Filmarr has no active connection of its kind. Errors of the
    block itself are not caught."""
    async with AsyncExitStack() as stack:
        try:
            adapter: T | None = await stack.enter_async_context(opened)
        except (LookupError, UnreadableCredentialsError):
            adapter = None
        yield adapter


def compact(data: dict[str, Any]) -> dict[str, Any]:
    """Without the empty fields: an agent reads every token."""
    return {key: value for key, value in data.items() if value is not None and value != []}
