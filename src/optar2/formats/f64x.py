"""Original single-sheet format, specification pp. 21–22."""

from ..common import digest
from .page import Page


def parse(data, limit):
    if len(data) > limit:
        raise ValueError("Page exceeds capacity")
    return Page("ff3-recovered.bin", 1, 1, len(data), digest(data), data)


def print_metadata(data):
    return len(data), digest(data)[:5]


def pages(data, name, split, limit):
    """The original format stores only the bytes of a single sheet."""
    if len(data) > limit:
        raise ValueError("Legacy format requires a single sheet")
    yield 1, 1, data
