from collections import deque

import numpy as np

from ..common import Unreadable
from .reader import Sheet


def matches(sheet, fields):
    # Check actual printed data, never positions or known pilots alone.
    hits = 0
    for i, (q, data) in fields.items():
        valid = (q > 0.07) & (sheet.q[i] > 0.07)
        if valid.sum() == 0:
            continue
        x = sheet.values[i, valid]
        y = data[valid]
        equal = ((x < 0) == (y < 0)).mean(1)
        if ((equal < 0.60) & (sheet.q[i, valid] > 0.32) & (q[valid] > 0.32)).any():
            return False
        hits += int((equal > 0.73).sum())
    return hits >= 4


class Memory:
    """Fuse distinct poses per tile. Unidentified crops wait for overlap (pp. 11–12)."""

    def __init__(self, p, fuse=True):
        self.sheet = Sheet(p)
        self.pending = deque()
        self.pending_bytes = 0
        self.fuse = fuse
        self.count = self.indirect = self.changed = 0
        self.samples = np.zeros_like(self.sheet.q, dtype="i")
        if fuse:
            # Three distinct views per tile, bounded RAM even on long sweeps.
            shape = (*self.sheet.q.shape, 3)
            self.weights = np.zeros(shape, "f")
            self.pose = np.full((*shape, 4), -100, "f")
            self.views = np.zeros((*shape, self.sheet.values.shape[-1]), "f")

    def accept(self, key, fields, pose):
        self.count += 1
        best = self.sheet.add(key, fields)
        if not self.fuse:
            self.changed += best
        for i, (q, data) in fields.items():
            ok = q > 0.005
            self.samples[i, ok] += 1
            if not self.fuse:
                continue
            # Repeated shots from practically the same camera pose compete
            # for a single slot. The best replacement wins.
            near = np.abs(self.pose[i] - pose).max(2) < 0.075
            slots = np.where(near.any(1), near.argmax(1), self.weights[i].argmin(1))
            rows = np.flatnonzero(ok & (q > self.weights[i, np.arange(len(q)), slots]))
            self.changed += len(rows)
            sel = slots[rows]
            self.pose[i, rows, sel] = pose
            self.weights[i, rows, sel] = q[rows]
            self.views[i, rows, sel] = data[rows]

    def push(self, key, fields, info):
        self.changed = 0
        if not fields:
            return 0
        if key and self.sheet.key and key != self.sheet.key:
            raise Unreadable("FOREIGN")
        before = self.count
        pose = np.float32(
            [
                *info["center"],
                np.log(min(info["pitch"])),
                np.arctan2(*info["axes"][0][::-1]),
            ]
        )
        if key:
            self.accept(key, fields, pose)
        else:
            # Compact sparse data while waiting for an overlap.
            packed = {i: (q, data[q > 0]) for i, (q, data) in fields.items()}
            size = sum(q.nbytes + d.nbytes for q, d in packed.values())
            self.pending.append((packed, pose, size))
            self.pending_bytes += size
            while self.pending_bytes > 64 * 1024**2 or len(self.pending) > 48:
                self.pending_bytes -= self.pending.popleft()[2]
        if self.sheet.key:
            changed = True
            while changed:
                changed = False
                for _ in range(len(self.pending)):
                    packed, pos, size = self.pending.popleft()
                    view = {}
                    for i, (q, d) in packed.items():
                        data = np.zeros((len(q), self.sheet.values.shape[-1]), "f")
                        data[q > 0] = d
                        view[i] = q, data
                    if matches(self.sheet, view):
                        self.accept(self.sheet.key, view, pos)
                        self.indirect += 1
                        self.pending_bytes -= size
                        changed = True
                    else:
                        self.pending.append((packed, pos, size))
        return self.count - before

    def combined(self):
        if not self.fuse:
            return self.sheet.values
        # Each observation already has a per-bit confidence. Downweight
        # views with poor pilots relative to the strongest view.
        w = self.weights / np.maximum(0.01, self.weights.max(axis=2, keepdims=True))
        result = np.einsum("ijk,ijkl->ijl", w, self.views)
        return np.clip(result, -12, 12)
