"""Counter-based random draws (semantics section 9, decision D7).

There is no generator object: every draw is a pure function of the seed, the step, a key and an
index, so nothing about randomness needs to be carried in state.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence


def draw(seed: int, step: int, key: str, index: int) -> int:
    """The first 8 bytes, big-endian, of SHA-256("{seed}:{step}:{key}:{index}")."""
    digest = hashlib.sha256(f"{seed}:{step}:{key}:{index}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def uniform(seed: int, step: int, key: str, index: int, a: int, b: int) -> int:
    """A uniform integer in a..b inclusive. Requires a <= b."""
    if b < a:
        raise ValueError("uniform(a, b) needs a <= b")
    return a + draw(seed, step, key, index) % (b - a + 1)


def shuffled(items: Sequence[str], seed: int, step: int, key: str) -> list[str]:
    """Fisher-Yates over the id-sorted list: for i from n - 1 down to 1, swap i with uniform(0, i)."""
    out = sorted(items)
    for i in range(len(out) - 1, 0, -1):
        j = uniform(seed, step, key, i, 0, i)
        out[i], out[j] = out[j], out[i]
    return out
