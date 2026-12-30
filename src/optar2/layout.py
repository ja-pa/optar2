"""Map packets to a sheet and back. Raster arrays use rows first, points use x first."""

from copy import copy

import numpy as np
from PIL import Image

from .common import Unreadable, digest
from .format import FORMATS
from .profiles import DEFAULT, resolve


class Layout:
    """Compiled profile. Field views share the full sheet's immutable tables."""

    def __init__(self, profile=DEFAULT):
        self.spec = spec = resolve(profile)
        self.profile = spec.name
        self.id = spec.profile_id
        self.name = spec.default_format
        sheet = spec.sheet
        field = sheet.field
        tile = field.tile
        self.base = np.float32(sheet.origin_dots)
        self.cell_width_dots, self.cell_height_dots = (
            tile.cell.width_dots,
            tile.cell.height_dots,
        )
        self.tile_side_cells = tile.columns
        self.field_size = np.array([field.width_dots, field.height_dots])
        self.cols = sheet.columns
        self.fields = sheet.rows * sheet.columns
        self.shape = (field.rows * tile.rows, field.columns * tile.columns)
        self.K = spec.information_bits
        self.chunk = self.K // 8 - spec.packet_overhead
        self.limit = spec.page_capacity_bytes
        spec.build(self)

    # Preserve the table export API used by web/tables.py.
    @property
    def slots(self):
        return self.data_cell_positions

    @property
    def pilots(self):
        return self.pilot_positions

    @property
    def copies(self):
        return self.header_copy_positions

    @property
    def counts(self):
        return self.data_tiles_per_field

    @property
    def perm(self):
        return self.bit_permutation

    @property
    def whiten(self):
        return self.whitening_mask

    @property
    def archive(self):
        return FORMATS[self.name]

    def packet(self, k, data):
        return self.spec.packet(self, k, data)

    def unpack(self, k, raw):
        return self.spec.unpack(self, k, raw)

    def label(self, i, doc, size):
        return self.spec.label(self, i, doc, size)

    def identity(self, i, b):
        return self.spec.identity(self, i, b)

    def codeword(self, k, data):
        """Apply parity, permute the protected bits and mask repetitive patterns."""
        code = self.spec.correction.encode(self, self.packet(k, data))
        return self.spec.mask(self, code)

    def origin(self, i):
        return self.base + np.float32([i % self.cols, i // self.cols]) * self.field_size

    def marker(self, i):
        (x, y), (right, bottom) = self.spec.marker_bounds()
        return self.origin(i) + np.float32(
            [[x, y], [right, y], [right, bottom], [x, bottom]]
        )

    def tile_view(self, grid):
        """View a field as [tile row, tile column, cell row, cell column]."""
        f = self.spec.sheet.field
        return grid.reshape(f.rows, f.tile.rows, f.columns, f.tile.columns).transpose(
            0, 2, 1, 3
        )

    def field(self, i):
        if self.data_tiles_per_field[i] == self.data_tile_count:
            return self
        layout = copy(self)
        layout.data_tile_count = int(self.data_tiles_per_field[i])
        layout.tiles = tuple(v[: layout.data_tile_count] for v in self.tiles)
        layout.pilot_positions = self.pilot_positions[
            : layout.data_tile_count * self.pilot_count
        ]
        layout.pilot_bits = self.pilot_bits[:, : len(layout.pilot_positions)]
        layout.data_cell_positions = self.data_cell_positions.reshape(
            self.data_tile_count, -1
        )[: layout.data_tile_count].ravel()
        return layout

    def words(self, values):
        return self.spec.deinterleave(values[self.active], self.spec.codeword_count)

    def sheet(self, data, caption="1 / 1", *, title=None):
        if len(data) > self.limit:
            raise ValueError("capacity")
        doc = self.spec.document_id(data)

        sheet = self.spec.sheet
        raw = self.spec.interleave(
            [self.codeword(i, data) for i in range(self.spec.codeword_count)], self.bits
        )
        page = np.full((sheet.height_dots, sheet.width_dots), 255, "B")
        # Each active tile consumes one row of the interleaved bit matrix.
        start = 0
        for i in range(self.fields):
            layout = self.field(i)
            cells = np.zeros(self.shape, "B")
            cells.ravel()[layout.pilot_positions] = layout.pilot_bits[i].ravel()
            block = raw[start : start + layout.data_tile_count]
            start += layout.data_tile_count
            cells.ravel()[layout.data_cell_positions] = block.ravel()
            dots = self.spec.render_field(layout, i, cells, doc, len(data))
            x, y = map(int, self.origin(i))
            page[y : y + dots.shape[0], x : x + dots.shape[1]] = dots
        im = Image.fromarray(page)
        self.spec.caption(self, im, data, caption, title)
        return im


def assemble(parts, count):
    if (
        len(parts) != count
        or {x[0] for x in parts} != set(range(count))
        or len({x[1] for x in parts}) != 1
    ):
        raise Unreadable("PARTS")
    data = b"".join(x[2] for x in sorted(parts))
    if (len(data), digest(data)) != parts[0][1]:
        raise Unreadable("DOCUMENT")
    return data
