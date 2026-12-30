"""Detect markers, fit the paper plane and refine each field locally."""

import cv2 as cv
import numpy as np

from ..common import Unreadable
from .reader import SAMPLES_PER_CELL, overlap, read_label, sample, transform


def detect(p, image):
    params = cv.aruco.DetectorParameters()
    params.minMarkerPerimeterRate = 0.014
    params.cornerRefinementMethod = cv.aruco.CORNER_REFINE_SUBPIX
    det = cv.aruco.ArucoDetector(p.dictionary, params)
    tags = {}
    for size in (1100, 1850):
        ratio = min(1, size / max(image.shape))
        small = cv.resize(image, None, fx=ratio, fy=ratio, interpolation=cv.INTER_AREA)
        boxes, ids, _ = det.detectMarkers(small)
        for tag, box in zip([] if ids is None else ids.ravel(), boxes):
            if tag >= p.fields or not p.has_marker[tag]:
                continue
            u = (box[0] + 0.5) * np.float32(image.shape[::-1]) / np.float32(
                small.shape[::-1]
            ) - 0.5
            edge = np.linalg.norm(u - np.roll(u, 1, axis=0), axis=1)
            if edge.min() < 15 or edge.max() > edge.min() * 1.8:
                continue
            tags.setdefault(int(tag), u)
        if len(tags) >= 3 or ratio == 1:
            break
    return tags


def fit(p, tags):
    if not tags:
        raise Unreadable("TAGS")
    s = np.float32([p.marker(i) for i in tags])
    t = np.float32(list(tags.values()))
    if len(tags) > 1:
        H, _ = cv.findHomography(s.reshape(-1, 2), t.reshape(-1, 2), cv.RANSAC, 9)
        if H is None:
            raise Unreadable("TAGS")
        err = np.linalg.norm(transform(s, H) - t, axis=2)
        good = err.max(1) < 16
        s, t = s[good], t[good]
    if not len(s):
        raise Unreadable("TAGS")
    H, _ = cv.findHomography(s.reshape(-1, 2), t.reshape(-1, 2))
    if H is None:
        raise Unreadable("TAGS")
    return H, s, t


def pose(H, image, p):
    if H is None or not np.isfinite(H).all() or abs(np.linalg.det(H)) < 1e-8:
        raise Unreadable("TAGS")
    c = transform([np.array(image.shape[::-1]) / 2], np.linalg.inv(H))[0]
    step = [p.cell_width_dots, p.cell_height_dots]
    axes = transform(c + np.diag(step), H) - transform([c], H)[0]
    pitch = np.linalg.norm(axes, axis=1)
    if not (
        1.1 < min(pitch) <= max(pitch) < 20
        and np.linalg.det(axes) > 0
        and max(pitch) < min(pitch) * 2.5
    ):
        raise Unreadable("DISTANCE")
    return {
        "center": ((c - p.base) / 1080).tolist(),
        "pitch": pitch.tolist(),
        "axes": axes.tolist(),
    }


def expand(p, image, H, s, t, info):
    # Bootstrap from checker centres inside a small neighbourhood. Refit twice,
    # growing the search radius only after a geometrically consistent fit.
    dx, dy = (p.cell_width_dots, p.cell_height_dots)
    ref = s.reshape(-1, 2)
    anchor = ref.mean(0)
    positions = []
    for i in range(p.fields):
        base = p.origin(i)
        if np.linalg.norm(base - anchor) > 2200:
            continue
        y, x = p.field(i).tiles
        side = p.tile_side_cells
        positions.extend(
            base + np.column_stack((x + 0.5, y + 0.5)) * [side * dx, side * dy]
        )
    points = np.float32(positions)
    for radius in (370, 800):
        near = points[np.linalg.norm(points - anchor, axis=1) < radius]
        if len(near) < 5:
            continue
        # The local crop normalises rectangular cells before matching.
        size = np.ceil(radius / np.array([dx, dy]) * SAMPLES_PER_CELL).astype(int) + 40
        warp = np.diag([dx / SAMPLES_PER_CELL, dy / SAMPLES_PER_CELL, 1.0])
        warp[:2, 2] = anchor - size * [dx / SAMPLES_PER_CELL, dy / SAMPLES_PER_CELL]
        rect = cv.warpPerspective(
            image,
            H @ warp,
            tuple(map(int, size * 2)),
            flags=cv.WARP_INVERSE_MAP | cv.INTER_LINEAR,
            borderValue=255,
        )
        half = p.checker_half_cells * SAMPLES_PER_CELL
        template = np.kron(1 - np.eye(2), np.full((half, half), 255)).astype("B")
        scores = cv.matchTemplate(rect, template, cv.TM_CCOEFF_NORMED)
        from .reader import peak

        pairs = []
        for pt, u in zip(near, transform(near, np.linalg.inv(warp))):
            hit = peak(scores, u[0] - half, u[1] - half, 23)
            if hit and hit[2] > 0.68:
                pairs.append((pt, np.array(hit[:2]) + half))
        if len(pairs) < 6:
            break
        a, b = map(np.float32, zip(*pairs))
        dest = transform(b, H @ warp)
        candidate, inliers = cv.findHomography(
            np.vstack([ref, a]), np.vstack([t.reshape(-1, 2), dest]), cv.RANSAC, 4
        )
        if (
            candidate is None
            or inliers.sum() < 0.65 * len(a)
            or np.max(np.linalg.norm(transform(s, candidate) - t, axis=2)) > 10
        ):
            break
        H = candidate
        info["expanded"] = int(inliers.sum())
    return H


class Locator:
    def __init__(self, p):
        self.p = p
        self.last = {}

    def measure(self, image):
        previous, self.last = self.last, {}
        p = self.p
        info = {}
        H, s, t = fit(p, detect(p, image))
        if len(s) < 3:
            H = expand(p, image, H, s, t, info)
        info.update(pose(H, image, p))
        key, fields = self.read(image, H, s, t, info)
        if not fields:
            raise Unreadable("PILOTS")
        if len(s) < 3 and not key and not overlap(previous, fields):
            raise Unreadable("UNCONFIRMED")
        self.last = fields
        return key, fields, info

    def read(self, image, H, s, t, info):
        p = self.p
        bases = np.float32([p.origin(i) for i in range(p.fields)])
        size = p.field_size
        centres = bases + size / 2
        corners = (
            bases[:, None, :] + np.float32([[0, 0], [1, 0], [1, 1], [0, 1]]) * size
        )
        uv = transform(corners, H)
        visible = (uv.max(1) > 0).all(1) & (uv.min(1) < image.shape[::-1]).all(1)
        if s is not None:
            err = (t - transform(s, H)).mean(1)
            refs = s.mean(1)
        fields = {}
        keys = set()
        pooled = []
        for i in np.flatnonzero(visible):
            i = int(i)
            if not cv.isContourConvex(uv[i]):
                continue
            local = H
            if s is not None:
                dist = np.linalg.norm(refs - centres[i], axis=1)
                if len(s) < 3 and dist.min() > 1100:
                    continue
                if len(s) >= 3:
                    weights = 1 / (1 + (dist / 350) ** 4)
                    local = H.copy()
                    local[:2] += (
                        np.average(err, axis=0, weights=weights)[:, None] * H[2]
                    )
            result = sample(p.field(i), i, image, local)
            if result is None:
                continue
            q, data, labels = result
            valid = q > 0.07
            if valid.sum() < 3:
                continue
            if labels:
                # For a common document, the field index changes only known
                # header bits and the corresponding linear CRC difference.
                diff = bytes(
                    a ^ b
                    for a, b in zip(p.label(i, bytes(12), 0), p.label(0, bytes(12), 0))
                )
                signs = 1 - 2 * np.unpackbits(np.frombuffer(diff, "B")).astype("f")
                pooled.append(sum(labels) * signs)
                for votes in [sum(labels)] + labels if len(labels) > 1 else labels:
                    key = read_label(p, i, votes)
                    if key:
                        keys.add(key)
                        break
            if len(keys) > 1:
                raise Unreadable("FOREIGN")
            # Retain soft values only at geometrically registered pilot checks.
            q[~valid] = 0
            if len(q) < p.data_tile_count:
                pad = p.data_tile_count - len(q)
                q = np.pad(q, (0, pad))
                data = np.pad(data, ((0, pad), (0, 0)))
            fields[i] = (q, data)
        if not keys and len(pooled) >= 2:
            k = read_label(p, 0, sum(pooled))
            if k:
                keys.add(k)
        return next(iter(keys), None), fields
