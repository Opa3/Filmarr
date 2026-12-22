"""A chat agent finds and requests films and series (``docs/hermes.md``).

Someone writes "get me Dune: Part Two" to an agent such as Hermes Agent, for example over
Matrix. The agent calls Filmarr's tools (``tools.py``, served at ``/mcp`` by ``api/mcp.py``):
search through Seerr, request under the account chosen in the settings, cancel such a request,
and how the services are; with their switches on also answer interventions and delete a title
(``decisions.py``). It shows the token of ``access.py``.
"""

from filmarr.core.hermes.base import Services, ToolError, ToolSpec
from filmarr.core.hermes.tools import ALL_TOOLS, TOOLS, HermesTools

__all__ = ["ALL_TOOLS", "TOOLS", "HermesTools", "Services", "ToolError", "ToolSpec"]
