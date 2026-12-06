"""Fejl, som modellen kan handle på.

Alle forventede fejl rejses som `ToolError`. MCP-SDK'et sender beskeden til modellen som et
værktøjsresultat med `is_error=True`. Uventede exceptions bliver til en generisk besked, så alt,
modellen skal kunne reagere på, skal gå gennem disse hjælpere.

Reglen for en god fejlbesked: hvad var galt, hvordan gyldige værdier ser ud, og hvilket kald der
løser det.
"""

from __future__ import annotations

from mcp.server.mcpserver.exceptions import ToolError

__all__ = ["ToolError", "SourceUnavailable", "source_unavailable"]


class SourceUnavailable(ToolError):
    """Kilden svarede ikke eller svarede med en serverfejl."""


def source_unavailable(source: str, detail: str) -> SourceUnavailable:
    return SourceUnavailable(
        f"{source} svarer ikke lige nu ({detail}). Det er en midlertidig fejl hos kilden, ikke i "
        "dit kald. Prøv igen om lidt, og sig til brugeren, at data ikke kunne hentes, hvis det "
        "bliver ved."
    )
