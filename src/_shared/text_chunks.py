# Copied from the shared library. Make changes there, not here.
"""Split long text into messages that fit a length limit."""

from __future__ import annotations

# Discord allows 2000 characters. This leaves a little room.
DISCORD_LIMIT = 1990


def chunk(content: str, limit: int = DISCORD_LIMIT) -> list[str]:
    """Split at a paragraph, line, sentence or word break, or mid-word if there is none."""
    if len(content) <= limit:
        return [content]

    out: list[str] = []
    rest = content
    while len(rest) > limit:
        window = rest[:limit]
        cut = limit
        for sep in ("\n\n", "\n", ". ", "! ", "? ", " "):
            found = window.rfind(sep)
            # Skip breaks in the first third, which would make tiny messages.
            if found > limit // 3:
                cut = found + len(sep)
                break
        out.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    if rest:
        out.append(rest)
    return out
