"""Layered normalized min-sum on the FF3 repeat-accumulate graph."""

from functools import lru_cache
import numpy as np
from .layout import Unreadable


@lru_cache(maxsize=1)
def layers(p):
    # Within each permutation bank, alternate parity rows never share a
    # variable. Bucket by degree so NumPy can update an entire layer at once.
    groups = []
    degree = np.diff(p.starts)
    for bank in np.split(np.arange(p.N - p.K), 3):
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
    v = np.empty(p.N + 1, "f")
    v[p.perm] = llr * (1 - 2 * p.whiten.astype("f"))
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
