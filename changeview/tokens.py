"""Estimate image tokens with Claude's published rule.

One token per 28x28-pixel patch, after the image is shrunk to fit the model's limits.
Other providers count differently, so treat these as estimates for them.
"""

from math import ceil, sqrt

TIERS = {"high": (2576, 4784), "standard": (1568, 1568)}


def image_tokens(width: int, height: int, tier: str = "high") -> int:
    max_edge, max_tokens = TIERS[tier]
    w, h = float(width), float(height)
    scale = min(1.0, max_edge / max(w, h))
    w, h = w * scale, h * scale
    count = ceil(w / 28) * ceil(h / 28)
    while count > max_tokens:
        shrink = min(0.995, sqrt(max_tokens / count))
        w, h = w * shrink, h * shrink
        count = ceil(w / 28) * ceil(h / 28)
    return count


def text_tokens(text: str) -> int:
    """Rough: four letters per token, but digits and symbols cost far more than letters."""
    dense = sum(not (c.isalpha() or c.isspace()) for c in text)
    return ceil((len(text) - dense) / 4 + dense / 2)
