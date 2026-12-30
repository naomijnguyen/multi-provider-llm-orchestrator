# Copied from the shared library. Make changes there, not here.
"""One model response, with what is known about how it ended."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Generation:
    """None in an optional field means the provider did not report it, not zero."""

    text: str
    finish_reason: str  # "stop", "length", "error" or the provider's own value
    raw_chars: int  # length before our own cut
    truncated_by_us: bool
    thinking_blocks: int | None = None
    # None when a thinking block came back without its text.
    thinking_chars: int | None = None
    reasoning_tokens: int | None = None
    reasoning_text: str | None = None

    @property
    def had_thinking(self) -> bool | None:
        """Prefers the token count, because blocks and text can be missing."""
        if self.reasoning_tokens is not None:
            return self.reasoning_tokens > 0
        return None if self.thinking_blocks is None else self.thinking_blocks > 0

    @property
    def hit_token_cap(self) -> bool:
        return self.finish_reason == "length"
