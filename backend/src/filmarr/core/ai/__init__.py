"""Language model features: guard rails, limits and the log of all calls (FP-23).

See ``docs/ki.md``. Every feature asks through ``AiService.ask`` and only ever returns a
suggestion that a person confirms in the web UI.
"""

from filmarr.core.ai.guard import Data
from filmarr.core.ai.service import (
    AiAnswerError,
    AiCallError,
    AiError,
    AiLimitReachedError,
    AiNotConfiguredError,
    AiRequest,
    AiResult,
    AiService,
    AiUsage,
    ClientFactory,
    configured_model,
)

__all__ = [
    "AiAnswerError",
    "AiCallError",
    "AiError",
    "AiLimitReachedError",
    "AiNotConfiguredError",
    "AiRequest",
    "AiResult",
    "AiService",
    "AiUsage",
    "ClientFactory",
    "Data",
    "configured_model",
]
