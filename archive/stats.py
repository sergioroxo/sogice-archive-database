"""Small statistics for reported rates: every rate is given with its n and a 95% interval.

Both outside design reviews of 19 November 2026 asked for this (docs/article/OUTSIDE-REVIEWS.md): a rate
measured on 50 items is a range, not a number. The Wilson score interval is used throughout because it
behaves well for small samples and for rates near 0 or 1; with no errors in n checks its upper bound is close
to the "rule of three" (about 3/n).
"""
from __future__ import annotations

import math

Z95 = 1.959964


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float] | None:
    """The 95% Wilson score interval for k successes in n trials, or None when n is 0."""
    if n <= 0:
        return None
    if not 0 <= k <= n:
        raise ValueError("k must be between 0 and n")
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, round(centre - half, 12)), min(1.0, round(centre + half, 12))


def rate(k: int, n: int) -> dict:
    """{"k", "n", "rate", "low", "high"} rounded to three places; rate and bounds None when n is 0."""
    bounds = wilson(k, n)
    return {"k": k, "n": n, "rate": round(k / n, 3) if n else None,
            "low": round(bounds[0], 3) if bounds else None, "high": round(bounds[1], 3) if bounds else None}


def shown(k: int, n: int) -> str:
    """'8% (4 of 49; 95% interval 3–19%)', or '– (0 of 0)'."""
    r = rate(k, n)
    if not n:
        return "– (0 of 0)"
    return f"{r['rate']:.0%} ({k} of {n}; 95% interval {r['low'] * 100:.0f}–{r['high']:.0%})"
