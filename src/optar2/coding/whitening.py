"""Reversible bit permutation and XOR mask (specification pp. 24–25)."""


def mask(layout, bits):
    return bits[layout.bit_permutation] ^ layout.whitening_mask


def restore(layout, scores, target):
    """XOR on a soft decision negates its sign, preserving its confidence."""
    target[layout.bit_permutation] = scores * (
        1 - 2 * layout.whitening_mask.astype("f")
    )
