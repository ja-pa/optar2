"""Immutable print specification. Reader thresholds are independent of this data."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Protocol

from .coding import interleaving, whitening
from .geometry import Sheet


class ErrorCorrection(Protocol):
    def initialize(self, layout, rng): ...
    def encode(self, layout, packet): ...
    def decode(self, layout, scores): ...


@dataclass(frozen=True)
class OpticalProfile(ABC):
    name: str
    profile_id: int
    sheet: Sheet
    codeword_count: int
    information_bits: int
    packet_overhead: int
    correction: ErrorCorrection
    default_format: str
    supported_formats: tuple[str, ...]

    @property
    def page_capacity_bytes(self):
        return self.codeword_count * (self.information_bits // 8 - self.packet_overhead)

    interleave = staticmethod(interleaving.interleave)
    deinterleave = staticmethod(interleaving.deinterleave)
    mask = staticmethod(whitening.mask)
    restore = staticmethod(whitening.restore)

    def make_locator(self, layout):
        """Override for profiles using a different detector or sampling model."""
        from .vision.locator import Locator

        return Locator(layout)

    @abstractmethod
    def document_id(self, data): ...

    @abstractmethod
    def packet(self, layout, k, data): ...

    @abstractmethod
    def unpack(self, layout, k, raw): ...

    @abstractmethod
    def label(self, layout, i, doc, size): ...

    @abstractmethod
    def identity(self, layout, i, b): ...

    @abstractmethod
    def fixed_label_bits(self): ...

    @abstractmethod
    def marker_bounds(self): ...

    @abstractmethod
    def render_field(self, layout, index, cells, doc, size): ...

    @abstractmethod
    def caption(self, layout, im, data, caption, title): ...

    @abstractmethod
    def build(self, layout):
        """Populate field maps and coding tables in the profile's specified order."""
        raise NotImplementedError
