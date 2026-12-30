"""Systematic repeat-accumulate code, FF3-64X pp. 7, 24 and 29."""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from ..common import Unreadable


@dataclass(frozen=True)
class RepeatAccumulate:
    banks: int

    def initialize(self, layout, rng):
        """Each bank partitions a fresh permutation of all K information bits."""
        parity = layout.N - layout.K
        if self.banks < 1 or parity < self.banks or parity % self.banks:
            raise ValueError("Parity rows must divide evenly between banks")
        rows = parity // self.banks
        if rows > layout.K:
            raise ValueError("Parity rows require at least one information bit")
        layout.banks = self.banks
        layout.starts = (
            np.arange(parity + 1, dtype=np.int64) * layout.K // rows
        ).astype("i")
        layout.edges = np.concatenate(
            [rng.permutation(layout.K) for _ in range(self.banks)]
        ).astype("i")

    def encode(self, layout, packet):
        bits = np.unpackbits(np.frombuffer(packet, np.uint8))
        sums = np.bitwise_xor.reduceat(bits[layout.edges], layout.starts[:-1])
        return np.r_[bits, np.bitwise_xor.accumulate(sums)]

    def decode(self, layout, scores):
        return minsum(layout, scores)


@lru_cache(maxsize=1)
def layers(p):
    # Within each permutation bank, alternate parity rows never share a
    # variable. Bucket by degree so NumPy can update an entire layer at once.
    groups = []
    degree = np.diff(p.starts)
    for bank in np.split(np.arange(p.N - p.K), p.banks):
        for parity in (0, 1):
            rows = bank[parity::2]
            for d in np.unique(degree):
                r = rows[degree[rows] == d]
                idx = p.edges[p.starts[r] + np.arange(d)[:, None]]
                # A sentinel zero bit terminates the first parity check.
                groups.append(
                    np.vstack(
                        (idx, p.K + r, np.where(r == 0, p.N, p.K + r - 1))
                    ).astype("i")
                )
    return groups


def minsum(p, llr, limit=80):
    """Undo masking and permutation, then update parity layers until all checks pass."""
    v = np.empty(p.N + 1, "f")
    p.spec.restore(p, llr, v)
    v[p.N] = 1e6
    groups = layers(p)
    messages = [np.zeros(g.shape, "f") for g in groups]
    for iteration in range(limit + 1):
        hard = v < 0
        check = np.logical_xor.reduceat(hard[p.edges], p.starts[:-1])
        check ^= hard[p.K : p.N]
        check[1:] ^= hard[p.K : p.N - 1]
        if not check.any():
            return np.packbits(hard[: p.K]).tobytes()
        if iteration == limit:
            break
        for ids, msg in zip(groups, messages):
            x = v[ids] - msg
            mag = np.abs(x)
            first = mag[0]
            second = np.full_like(first, np.inf)
            for row in mag[1:]:
                second = np.minimum(second, np.maximum(first, row))
                first = np.minimum(first, row)
            signs = np.signbit(x)
            negative = signs ^ np.bitwise_xor.reduce(signs)
            msg[:] = np.minimum(22, 0.8 * np.where(mag == first, second, first))
            np.negative(msg, out=msg, where=negative)
            v[ids] = x + msg
    raise Unreadable("Insufficient reliable data for error correction")
