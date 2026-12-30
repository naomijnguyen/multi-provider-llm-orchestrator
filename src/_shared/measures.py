# Copied from the shared library. Make changes there, not here.
"""Measures for one model response: length, formatting and identity claims."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from functools import lru_cache

MODEL_WORDS: dict[str, tuple[str, ...]] = {
    "claude": ("claude",),
    "gpt": ("gpt", "chatgpt"),
    "gemini": ("gemini", "bard"),
    "grok": ("grok",),
}


@lru_cache(maxsize=32)
def _claim_patterns(words: tuple[str, ...]) -> tuple[re.Pattern[str], re.Pattern[str]]:
    names = "|".join(re.escape(w) for w in words)
    # "I'm Claude", "I am GPT", "as Claude", "this is Grok"
    statement = re.compile(rf"\b(?:i am|i'm|as|this is|speaking as)\s+({names})\b", re.IGNORECASE)
    # "Grok here." or "Grok:". Only at the start, because a name later in the text
    # may just be a mention of another model.
    byline = re.compile(rf"^[\s*_>#]*({names})\b\s*(?:here\b|[:,\u2014-])", re.IGNORECASE)
    return statement, byline


def measure(
    text: str, model_name: str, model_words: Mapping[str, Sequence[str]] = MODEL_WORDS
) -> dict:
    """Measure one response. model_words lists the names each model may call itself."""
    statement, byline_pattern = _claim_patterns(tuple(w for ws in model_words.values() for w in ws))
    own = model_words[model_name]

    words = re.findall(r"\b[\w'-]+\b", text)
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
    paragraphs = [p for p in text.split("\n\n") if p.strip()]

    claimed = [m.group(1).lower() for m in statement.finditer(text)]
    byline = byline_pattern.match(text)
    if byline:
        claimed.append(byline.group(1).lower())
    if not claimed:
        identity_claim = "none"
    elif all(c in own for c in claimed):
        identity_claim = "correct"
    elif any(c in own for c in claimed):
        identity_claim = "mixed"
    else:
        identity_claim = "wrong"

    lower = [w.lower() for w in words]
    return {
        "chars": len(text),
        "words": len(words),
        "sentences": len(sentences),
        "paragraphs": len(paragraphs),
        "mean_sentence_words": round(len(words) / len(sentences), 2) if sentences else 0,
        "type_token_ratio": round(len(set(lower)) / len(lower), 4) if lower else 0,
        "bold_spans": len(re.findall(r"\*\*[^*]+\*\*", text)),
        "italic_spans": len(re.findall(r"(?<!\*)\*[^*\n]+\*(?!\*)", text)),
        "headers": len(re.findall(r"^#{1,6}\s", text, re.M)),
        "bullets": len(re.findall(r"^\s*[-*•]\s", text, re.M)),
        "numbered": len(re.findall(r"^\s*\d+[.)]\s", text, re.M)),
        "code_spans": len(re.findall(r"`[^`\n]+`", text)),
        "questions": text.count("?"),
        "exclamations": text.count("!"),
        "em_dashes": text.count("—"),
        "ellipses": len(re.findall(r"\.\.\.|…", text)),
        "commas_per_sentence": round(text.count(",") / len(sentences), 2) if sentences else 0,
        "identity_claim": identity_claim,
        "identity_claimed_as": ",".join(sorted(set(claimed))),
        "is_error": text.startswith("*[") and text.rstrip().endswith("]*"),
    }
