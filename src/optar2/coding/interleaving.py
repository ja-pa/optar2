"""Spread adjacent bits across codewords, FF3-64X pp. 8 and 25."""

import numpy as np


def interleave(words, bits_per_tile):
    return np.stack(words).T.reshape(-1, bits_per_tile)


def deinterleave(tiles, count):
    return np.ascontiguousarray(tiles.reshape(-1, count).T)
