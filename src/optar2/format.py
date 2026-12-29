"""FF3-64X archive framing, inside a verified F64M page."""

from dataclasses import dataclass
import re
import struct
from .layout import digest, Unreadable

HEADER = struct.Struct(">BHHQ32sB")
LIMIT = 200264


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


@dataclass(frozen=True)
class Page:
    name: str
    index: int
    count: int
    size: int
    sha: bytes
    payload: bytes

    @property
    def key(self):
        return self.name, self.count, self.size, self.sha


def pages(data, name, split=False):
    label = filename(name).encode()
    capacity = LIMIT - HEADER.size - len(label)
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


def parse(data, legacy=False):
    if legacy:
        return Page("ff3-recovered.bin", 1, 1, len(data), digest(data), data)
    if len(data) < HEADER.size:
        raise Unreadable("Short metadata")
    version, i, n, size, sha, length = HEADER.unpack_from(data)
    cap = LIMIT - HEADER.size - length
    body = data[HEADER.size + length :]
    if (
        version != 1
        or len(data) < HEADER.size + length
        or not 1 <= i <= n
        or n != max(1, (size + cap - 1) // cap)
        or len(body) != min(cap, size - (i - 1) * cap)
    ):
        raise Unreadable("Invalid page metadata")
    name = filename(data[HEADER.size : HEADER.size + length].decode())
    return Page(name, i, n, size, sha, body)


def join(parts):
    by_index = {}
    first = None
    for page in parts:
        if by_index and page.key != first.key:
            raise Unreadable("Mixed archives")
        if not by_index:
            first = page
        if by_index.setdefault(page.index, page) != page:
            raise Unreadable("Conflicting copies")
    if not by_index:
        raise Unreadable("No readable pages")
    missing = sorted(set(range(1, first.count + 1)) - by_index.keys())
    if missing:
        raise Unreadable("Missing pages: " + ", ".join(map(str, missing)))
    data = b"".join(by_index[i].payload for i in sorted(by_index))
    if len(data) != first.size or digest(data) != first.sha:
        raise Unreadable("File SHA-256 mismatch")
    return first.name, data
