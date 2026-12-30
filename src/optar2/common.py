"""Integrity checks shared by archive framing and optical packets."""

from hashlib import sha256


class Unreadable(ValueError):
    pass


def digest(data):
    return sha256(data).digest()
