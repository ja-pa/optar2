"""FF3-64X archive framing, inside a verified F64M page."""

import re
import struct

from ..common import Unreadable, digest
from .page import Page

HEADER = struct.Struct(">BHHQ32sB")


def filename(name):
    if (
        not name
        or len(name.encode()) > 255
        or re.search(r'[\x00-\x1f<>:"/\\|?*\x7f]', name)
        or name.endswith((".", " "))
        or re.match(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)", name)
    ):
        raise ValueError(
            "Expected a portable filename (1 to 255 UTF-8 bytes, no paths)"
        )
    return name


def pages(data, name, split, limit):
    label = filename(name).encode()
    capacity = limit - HEADER.size - len(label)
    if capacity <= 0:
        raise ValueError("Page too small for metadata")
    count = max(1, (len(data) + capacity - 1) // capacity)
    if count > 65535:
        raise ValueError("Too many pages")
    if count > 1 and not split:
        raise ValueError(
            f"Requires {count} sheets. Use --split to create separate PDFs."
        )
    sha = digest(data)
    for i in range(count):
        head = HEADER.pack(1, i + 1, count, len(data), sha, len(label))
        yield i + 1, count, head + label + data[i * capacity : (i + 1) * capacity]


def parse(data, limit):

    if not HEADER.size <= len(data) <= limit:
        raise Unreadable("Short metadata")
    version, i, n, size, sha, length = HEADER.unpack_from(data)
    cap = limit - HEADER.size - length
    body = data[HEADER.size + length :]
    if (
        cap <= 0
        or version != 1
        or len(data) < HEADER.size + length
        or not 1 <= i <= n
        or n != max(1, (size + cap - 1) // cap)
        or len(body) != min(cap, size - (i - 1) * cap)
    ):
        raise Unreadable("Invalid page metadata")
    name = filename(data[HEADER.size : HEADER.size + length].decode())
    return Page(name, i, n, size, sha, body)


def print_metadata(data):
    _, _, _, size, sha, _ = HEADER.unpack_from(data)
    return size, sha[:5]
