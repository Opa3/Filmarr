"""A language model that answers from a list, for the tests of every AI feature."""

import json
from typing import Any, Literal

from filmarr.integrations.ai.base import ChatAnswer, ChatMessage
from filmarr.integrations.base import IntegrationError, ServiceStatus


class FakeAiClient:
    """A language model that answers from a list. ``asked`` keeps every request."""

    name = "Fake AI"

    def __init__(
        self,
        *answers: ChatAnswer | IntegrationError,
        model: str = "claude-opus-5-5",
    ) -> None:
        self.answers = list(answers)
        self.model = model
        self.asked: list[tuple[list[ChatMessage], dict[str, Any] | None]] = []
        self.closed = 0

    @classmethod
    def json(cls, payload: dict[str, Any], **kwargs: Any) -> "FakeAiClient":
        return cls(answer(payload), **kwargs)

    async def test(self) -> ServiceStatus:
        return ServiceStatus(ok=True, message="fake")

    async def list_models(self) -> list[str]:
        return [self.model]

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        schema: dict[str, Any] | None = None,
        max_output_tokens: int | None = None,
    ) -> ChatAnswer:
        self.asked.append((messages, schema))
        if not self.answers:
            raise AssertionError("the fake AI was asked more often than expected")
        reply = self.answers.pop(0)
        if isinstance(reply, IntegrationError):
            raise reply
        return reply

    async def aclose(self) -> None:
        self.closed += 1


def answer(
    payload: dict[str, Any] | str,
    *,
    input_tokens: int = 1000,
    output_tokens: int = 200,
    model: str = "claude-opus-5-5",
    finish: Literal["done", "length", "refused"] = "done",
) -> ChatAnswer:
    content = payload if isinstance(payload, str) else json.dumps(payload)
    return ChatAnswer(
        content=content,
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        finish=finish,
    )
