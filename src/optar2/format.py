"""Archive dispatch and reassembly. Capacity comes from the optical profile."""

from .common import Unreadable, digest
from .formats import f64m, f64x
from .formats.page import Page
from .profiles import DEFAULT

__all__ = ["HEADER", "LIMIT", "Page", "join", "pages", "parse"]

FORMATS = {"F64M": f64m, "F64X": f64x}
# Compatibility aliases for callers using the original default format.
HEADER = f64m.HEADER
LIMIT = DEFAULT.page_capacity_bytes


def pages(data, name, split=False, *, profile=DEFAULT):
    return FORMATS[profile.default_format].pages(
        data, name, split, profile.page_capacity_bytes
    )


def parse(data, legacy=False, *, profile=DEFAULT, archive=None):
    if archive is None:
        archive = "F64X" if legacy else profile.default_format
    if archive not in profile.supported_formats:
        raise Unreadable("Unsupported archive format")
    return FORMATS[archive].parse(data, profile.page_capacity_bytes)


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
