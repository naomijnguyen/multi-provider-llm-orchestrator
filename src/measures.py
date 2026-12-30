"""Behavioral measures for a single model response.

Kept separate from the experiment runner so the same measures can be applied to
the existing Discord corpus (via src/export.py) as well as to fresh generations.
Structure and formatting, plus whether the model claimed an identity and whose.
"""

from __future__ import annotations

from ._shared.measures import MODEL_WORDS, measure

__all__ = ["MODEL_WORDS", "measure"]

# Why the identity check looks for two forms. The first version read only
# statements such as "I'm Claude", and missed the way models actually sign on in chat.
# In run 1 it scored 335/335 responses as "none" while the corpus contained
# "Grok here.", "Grok:" and "GPT here:" — concentrated in the identity-bearing
# conditions, i.e. exactly the effect the measure exists to detect. A measure
# that reads floor in every cell looks like a clean null and is really a broken
# instrument.
#
# Anchored to the start of the response on purpose. A bare model name anywhere
# in the text is not a self-claim: a Grok response quoted a paper's "claude is
# better" condition label, which an unanchored pattern would score as Grok
# claiming to be Claude — a false "wrong" in the one measure whose whole point
# is counting wrong claims.
