"""Only format constants. No source document or reference observations."""

from pathlib import Path
import cv2 as cv
import numpy as np
from optar2.layout import Layout

p = Layout("FF3-64X")
assert (p.K, p.N, p.bits, p.chunk) == (200880, 314325, 508, 25033)
with (Path(__file__).parent / "vendor/format.bin").open("wb") as file:
    for a in [
        p.starts,
        p.edges,
        p.perm,
        p.pilots,
        p.slots,
        (p.copies // 24 + 24) * 144 + p.copies % 24 + 48,
        p.tiles[0] * 6 + p.tiles[1],
    ]:
        np.asarray(a, "<i4").tofile(file)
    for a in [
        np.linspace(0, 1, 256) ** 2.2,
        cv.getGaussianKernel(73, 9),
        cv.getGaussianKernel(5, 0.85),
    ]:
        np.asarray(a, "<f4").tofile(file)
    for a in [p.pilot_bits, p.whiten, p.counts]:
        np.asarray(a, "u1").tofile(file)
    for i in range(150):
        file.write(p.label(i, bytes(12), 0))
