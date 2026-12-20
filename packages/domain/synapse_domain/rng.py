"""Deterministic, portable pseudo-random number generator.

SplitMix64 is used instead of :mod:`random` because:

* its output is identical on every platform and Python version, and
* it is trivial to port to TypeScript (BigInt) for the browser replay engine,
  so the two implementations can be checked against shared fixtures.

The whole generator state is a single 64-bit integer, which makes it easy to
snapshot, hash and restore.
"""

from __future__ import annotations

MASK64 = (1 << 64) - 1
_GOLDEN = 0x9E3779B97F4A7C15


class Rng:
    __slots__ = ("state",)

    def __init__(self, seed: int) -> None:
        self.state = seed & MASK64

    def next_u64(self) -> int:
        self.state = (self.state + _GOLDEN) & MASK64
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        return z ^ (z >> 31)

    def below(self, n: int) -> int:
        """Uniform integer in ``[0, n)`` without modulo bias."""
        if n <= 0:
            raise ValueError("n must be positive")
        limit = (MASK64 + 1) - ((MASK64 + 1) % n)
        while True:
            value = self.next_u64()
            if value < limit:
                return value % n

    def between(self, lo: int, hi: int) -> int:
        """Uniform integer in ``[lo, hi]`` (inclusive)."""
        if hi < lo:
            raise ValueError("hi must be >= lo")
        return lo + self.below(hi - lo + 1)

    def chance(self, numerator: int, denominator: int) -> bool:
        return self.below(denominator) < numerator

    def derive(self, label: int) -> "Rng":
        """Independent child stream; does not advance this generator."""
        return Rng(self.state ^ ((label * _GOLDEN) & MASK64))
