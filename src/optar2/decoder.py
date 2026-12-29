from pathlib import Path
import cv2 as cv
import numpy as np
from .format import join, parse
from .layout import Layout, Unreadable, assemble, digest
from .locator import Locator
from .memory import Memory, matches
from .ldpc import minsum


def recover(p, m):
    packets = []
    words = p.words(m.combined())
    retry = None
    for i, w in enumerate(words):
        try:
            part = p.unpack(i, minsum(p, w))
        except Unreadable:
            if retry is None:
                weights = m.weights**2
                weights /= np.maximum(0.001, weights.max(2, keepdims=True))
                retry = p.words(
                    np.clip(np.einsum("ijk,ijkl->ijl", weights, m.views), -12, 12)
                )
            part = p.unpack(i, minsum(p, retry[i]))
        packets.append(part)
    if len(set(x[0] for x in packets)) != 1:
        raise Unreadable("Mixed packet versions")
    data = assemble([x[1:] for x in packets], 8)
    if (digest(data)[:12], len(data)) != m.sheet.key:
        raise Unreadable("Wrong sheet")
    return parse(data, packets[0][0] == b"F64X")


def decode(images):
    """Return (filename, bytes) for one archive from scans or photographs."""
    if isinstance(images, (str, Path)):
        images = [images]
    p = Layout("FF3-64X")
    loc = Locator(p)
    groups = {}
    pending = Memory(p)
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
            pending = Memory(p)
        if key:
            target = groups[key]
        else:
            target = next(
                (m for m in groups.values() if matches(m.sheet, fields)), pending
            )
        target.push(key, fields, info)

        # Discard full-page confidence maps as soon as a scan verifies.
        if key and (target.sheet.q > 0).sum() >= 4800:
            try:
                finished[key] = recover(p, target)
            except Unreadable:
                continue
            del groups[key]
    return join([*finished.values(), *(recover(p, m) for m in groups.values())])
