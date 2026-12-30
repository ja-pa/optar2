from pathlib import Path

import cv2 as cv
import numpy as np

from .common import Unreadable
from .format import join, parse
from .layout import Layout, assemble
from .profiles import DEFAULT
from .vision.memory import Memory, matches


def recover(layout, m):
    """Try weighted views first, then emphasize stronger observations on failure."""
    packets = []
    words = layout.words(m.combined())
    retry = None
    for i, w in enumerate(words):
        try:
            part = layout.unpack(i, layout.spec.correction.decode(layout, w))
        except Unreadable:
            if retry is None:
                weights = m.weights**2
                weights /= np.maximum(0.001, weights.max(2, keepdims=True))
                retry = layout.words(
                    np.clip(np.einsum("ijk,ijkl->ijl", weights, m.views), -12, 12)
                )
            part = layout.unpack(i, layout.spec.correction.decode(layout, retry[i]))
        packets.append(part)
    if len({x[0] for x in packets}) != 1:
        raise Unreadable("Mixed packet versions")
    data = assemble([x[1:] for x in packets], layout.spec.codeword_count)
    if (layout.spec.document_id(data), len(data)) != m.sheet.key:
        raise Unreadable("Wrong sheet")
    return parse(data, profile=layout.spec, archive=packets[0][0].decode("ascii"))


def decode(images, *, profile=DEFAULT):
    """Return (filename, bytes) for one archive from scans or photographs."""
    if isinstance(images, (str, Path)):
        images = [images]
    layout = Layout(profile)
    loc = layout.spec.make_locator(layout)
    groups = {}
    pending = Memory(layout)
    finished = {}
    for path in images:
        buf = Path(path).read_bytes()
        img = cv.imdecode(np.frombuffer(buf, np.uint8), 0) if buf else None
        if img is None:
            raise ValueError(f"Unreadable image: {path}")
        try:
            key, fields, info = loc.measure(img)
        except Unreadable as exc:
            if str(exc) == "FOREIGN":
                raise
            continue
        if key in finished:
            continue
        if key and key not in groups:
            groups[key] = pending
            pending = Memory(layout)
        if key:
            target = groups[key]
        else:
            target = next(
                (m for m in groups.values() if matches(m.sheet, fields)), pending
            )
        target.push(key, fields, info)

        # Discard full-page confidence maps as soon as a scan verifies.
        if key and (target.sheet.q > 0).sum() >= layout.active.sum() * (32 / 33):
            try:
                finished[key] = recover(layout, target)
            except Unreadable:
                continue
            del groups[key]
    return join([*finished.values(), *(recover(layout, m) for m in groups.values())])
