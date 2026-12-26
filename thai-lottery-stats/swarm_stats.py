"""Small pure statistics helpers shared by the Super Swarm modules (stdlib only)."""

import math

EXPECTED_PER_DRAW = 5 / 1_000_000  # five distinct tickets vs a 6-digit first prize


def wilson(hits, draws, z=1.96):
    """95% Wilson score interval for hits/draws; returns (low, high) or None for no draws."""
    draws = int(draws)
    if draws <= 0:
        return None
    hits = max(0, min(int(hits), draws))
    p = hits / draws
    denom = 1.0 + z * z / draws
    centre = (p + z * z / (2 * draws)) / denom
    half = z * math.sqrt(p * (1 - p) / draws + z * z / (4 * draws * draws)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def matched_positions(actual, ticket):
    """Number of equal digits at the same position (6-digit strings, left-aligned)."""
    actual, ticket = str(actual), str(ticket)
    return sum(1 for a, b in zip(actual, ticket) if a == b)
