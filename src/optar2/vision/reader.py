from itertools import combinations

import cv2 as cv
import numpy as np

from ..common import Unreadable

# Camera resampling resolution is independent of the printer dots per cell.
SAMPLES_PER_CELL = 3


def peak(score, x, y, radius):
    x, y = round(x), round(y)
    if (
        min(x, y) < radius
        or x + radius >= score.shape[1]
        or y + radius >= score.shape[0]
    ):
        return None
    patch = score[y - radius : y + radius + 1, x - radius : x + radius + 1]
    _, q, _, (u, v) = cv.minMaxLoc(patch)
    if q < 0.57 or min(u, v, 2 * radius - u, 2 * radius - v) == 0:
        return None

    def refine(l, r):
        return 0.5 * (l - r) / (l + r - 2 * q - 1e-7)

    return (
        x + u - radius + refine(patch[v, u - 1], patch[v, u + 1]),
        y + v - radius + refine(patch[v - 1, u], patch[v + 1, u]),
        q,
    )


def estimate(p, a, *, full=False):
    """Fit local filters to known pilots (pp. 10, 32). Input is [row, column, channel].
    Positive scores favor white. Overlapping pilot windows stabilize edges.
    """
    h, w, c = a.shape
    rad = 3 if c == 1 else 2
    span = 2 * rad + 1
    patches = np.lib.stride_tricks.sliding_window_view(
        np.pad(a, ((rad, rad), (rad, rad), (0, 0)), mode="reflect"),
        (span, span),
        axis=(0, 1),
    )
    yy, xx = np.divmod(p.pilot_positions, w)
    target = 1.0 - 2.0 * p.known.astype("f")
    out = np.zeros_like(a)
    for y in range(0, h, 96):
        for x in range(0, w, 96):
            use = (yy >= y - 48) & (yy < y + 144) & (xx >= x - 48) & (xx < x + 144)
            A = patches[yy[use], xx[use]].reshape(use.sum(), -1)
            T = target[use]
            kernel = np.linalg.solve(
                A.T @ A + np.eye(A.shape[1], dtype="f") * 0.06, A.T @ T
            )
            fit = A @ kernel
            gain = (fit * T).mean(0)
            var = np.maximum(0.012, ((fit - T * gain) ** 2).mean(0))
            area = out[y : y + 96, x : x + 96]
            data = patches[y : y + 96, x : x + 96].reshape(area.size // c, -1)
            scores = data @ kernel
            area[:] = (scores * (2 * gain / var)).reshape(area.shape)
    if full:
        return np.clip(out[..., 0], -12, 12)
    return np.clip(out.reshape(-1, c)[p.data_cell_positions].ravel(), -12, 12)


def transform(points, H):
    a = np.float32(points)
    return cv.perspectiveTransform(a.reshape(1, -1, 2), H).reshape(a.shape)


def sample(p, i, image, H):
    # Local checkerboard centres refine the global projective transform.
    scale = SAMPLES_PER_CELL
    side = p.tile_side_cells
    half = p.checker_half_cells * scale
    step = side * scale
    height, width = p.shape
    from copy import copy

    p = copy(p)
    p.known = p.pilot_bits[i]
    x, y = p.origin(i)
    dx, dy = p.cell_width_dots, p.cell_height_dots
    factor = dx / scale
    warp = H @ np.array(
        [[factor, 0, x + factor / 2], [0, dy / scale, y + dy / (2 * scale)], [0, 0, 1]]
    )
    rect = cv.warpPerspective(
        image,
        warp,
        (width * scale, height * scale),
        flags=cv.WARP_INVERSE_MAP | cv.INTER_LINEAR,
        borderValue=255,
    )
    template = np.kron(1 - np.eye(2), np.full((half, half), 255)).astype("B")
    score = cv.matchTemplate(rect, template, cv.TM_CCOEFF_NORMED)
    off = np.zeros((height // side, width // side, 2), "f")
    quality = np.zeros((height // side, width // side), "f")
    for r, c in list(zip(*p.tiles)) + p.headers:
        u, v = c * step + step // 2 - half, r * step + step // 2 - half
        hit = peak(score, u, v, 21)
        if hit:
            off[r, c] = hit[0] - u, hit[1] - v
            quality[r, c] = hit[2]
    if not quality.any():
        return None
    good = quality > 0

    # Fill missing crosses from neighbours. Reject isolated false correlations.
    def smooth(a):
        return cv.GaussianBlur(a, (5, 5), 0.85)

    local = smooth(off) / np.maximum(0.001, smooth(good.astype("f")))[..., None]
    good &= np.linalg.norm(off - local, axis=2) < 5
    off[~good] = local[~good]
    off = np.pad(off, ((1, 1), (1, 1), (0, 0)), mode="reflect", reflect_type="odd")
    delta = cv.resize(
        off, (width + 2 * side, height + 2 * side), interpolation=cv.INTER_LINEAR
    )[side:-side, side:-side]
    yy, xx = np.indices(p.shape, "f")
    a = cv.remap(
        cv.GaussianBlur(rect, (3, 3), 0.55),
        xx * scale + scale // 2 + delta[:, :, 0],
        yy * scale + scale // 2 + delta[:, :, 1],
        cv.INTER_LINEAR,
    )
    linear = (a.astype("f") / 255) ** 2.2
    avg = cv.GaussianBlur(linear, (0, 0), 9)

    full = estimate(p, ((linear - avg) / np.maximum(avg, 0.05))[..., None], full=True)
    labels = [
        p.tile_view(full)[pos].ravel()[p.header_copy_positions].sum(0)
        for pos in p.headers
        if good[pos]
    ]
    data = full.ravel()[p.data_cell_positions].reshape(p.data_tile_count, -1)
    pilot = full.ravel()[p.pilot_positions] * (1 - 2 * p.known.ravel().astype("f"))
    pilot = pilot.reshape(p.data_tile_count, -1)
    y0, x0 = p.tiles
    corners = np.stack([x0, y0], axis=1)[:, None, :] + np.array(
        [[0, 0], [1, 0], [0, 1], [1, 1]]
    )
    uv = transform(np.array([x, y]) + corners * side * [dx, dy], H)
    visible = ((uv > 1) & (uv < np.array(image.shape[::-1]) - 2)).all((1, 2))
    q = np.clip(pilot.mean(1) / 12, 0, 1) * quality[p.tiles]
    q *= visible & good[p.tiles] & ((pilot > 0).sum(1) >= 0.70 * pilot.shape[1])

    return q, data, labels


def read_label(p, i, votes):
    bits = (votes < 0).astype("B")
    fixed = np.unpackbits(np.frombuffer(p.label(i, bytes(12), 0), "B"))
    const = p.spec.fixed_label_bits()
    if (bits[const] != fixed[const]).sum() > 16:
        return None
    bits[const] = fixed[const]
    weak = np.argsort(
        np.where(np.isin(np.arange(bits.size), const), np.inf, abs(votes))
    )[:20]
    for changes in (
        [()]
        + [(k,) for k in weak]
        + list(combinations(weak, 2))
        + list(combinations(weak[:13], 3))
    ):
        b = bits.copy()
        b[list(changes)] ^= 1
        try:
            return p.identity(i, np.packbits(b).tobytes())
        except Unreadable:
            pass
    return None


class Sheet:
    def __init__(self, p):
        self.p = p
        self.key = None
        self.q = np.zeros((p.fields, p.data_tile_count), "f")
        self.active = p.active
        self.values = np.zeros((len(self.q), p.data_tile_count, p.bits), "f")
        self.last = 0

    def add(self, key, fields):
        if not key:
            raise Unreadable("IDENTITY")
        if self.key and self.key != key:
            raise Unreadable("FOREIGN")
        self.key = key
        count = 0
        for i, (q, data) in fields.items():
            better = q > self.q[i] + 0.005
            self.q[i, better] = q[better]
            self.values[i, better] = data[better]
            count += int(better.sum())
        return count


def overlap(a, b):
    # Require the same random printed data, not merely the same tag IDs.
    matches = 0
    for i in a.keys() & b.keys():
        qa, xa = a[i]
        qb, xb = b[i]
        mask = (qa > 0.22) & (qb > 0.22)
        if not mask.any():
            continue
        same = ((xa[mask] > 0) == (xb[mask] > 0)).mean(1)
        if (same < 0.65).any():
            return False
        matches += int((same > 0.84).sum())
    return matches >= 3
