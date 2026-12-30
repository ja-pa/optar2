"""FF3-64X print specification, docs/OPTAR2-FF3-64X.pdf pp. 19–27.

Field map (p. 4). H carries two copies of the field header. M is a
2×2 reservation for the marker including its white margin. In unmarked
fields those four tiles carry data *after* all the regular D positions.

    D D D D D D
    D D H D D D
    D D M M D D
    D D M M D D
    D D D D D D
    D D D D D D
"""

import struct
import zlib
from dataclasses import dataclass, replace

import cv2 as cv
import numpy as np
from PIL import ImageDraw, ImageFont

from ..coding.ldpc import RepeatAccumulate
from ..common import Unreadable, digest
from ..geometry import Cell, Field, Sheet, Tile
from ..profile import OpticalProfile

CELL = Cell(width_dots=3, height_dots=3)
TILE = Tile(columns=24, rows=24, cell=CELL)
FIELD = Field(columns=6, rows=6, tile=TILE)
SHEET = Sheet(
    width_dots=4961,
    height_dots=7016,
    dpi=600,
    paper_mm=(210, 297),
    origin_dots=(320, 268),
    columns=10,
    rows=15,
    field=FIELD,
)

HEADER = struct.Struct(">4s4sBI32s")
PREFIX = struct.Struct(">4sBBBB12sHHI")
DIGEST_BYTES = 32


@dataclass(frozen=True)
class FF3Profile(OpticalProfile):
    seed: int = 20261241
    checker_side_cells: int = 6
    pilot_count: int = 32
    header_tile: int = 8
    marker_dictionary: int = cv.aruco.DICT_4X4_250
    magic: bytes = b"OF03"

    @property
    def marker_tiles(self):
        """Four central tiles, in row-major order."""
        field = self.sheet.field
        return tuple(
            row * field.columns + col
            for row in (field.rows // 2 - 1, field.rows // 2)
            for col in (field.columns // 2 - 1, field.columns // 2)
        )

    def variant(
        self, *, name, profile_id, cell_width_dots, cell_height_dots, **changes
    ):
        """Keep the field grid and payload capacity. Reject variants that exceed the paper."""
        field = self.sheet.field
        tile = replace(field.tile, cell=Cell(cell_width_dots, cell_height_dots))
        sheet = replace(self.sheet, field=replace(field, tile=tile))
        if self.name == name or self.profile_id == profile_id:
            raise ValueError("A variant requires a distinct name and profile ID")
        return replace(self, name=name, profile_id=profile_id, sheet=sheet, **changes)

    def document_id(self, data):
        return digest(data)[:12]

    def render_field(self, layout, i, cells, doc, size):
        """Stamp header and registration checks before expanding cells into print dots."""
        tiles = layout.tile_view(cells)
        bits = np.unpackbits(np.frombuffer(layout.label(i, doc, size), "B"))
        for header in layout.headers:
            tiles[header][
                np.divmod(layout.header_copy_positions, layout.tile_side_cells)
            ] = bits
        m, h = layout.tile_side_cells // 2, layout.checker_half_cells
        tiles[:, :, m - h : m, m - h : m] = tiles[:, :, m : m + h, m : m + h] = 1
        dots = (
            ((1 - cells) * 255)
            .repeat(layout.cell_height_dots, 0)
            .repeat(layout.cell_width_dots, 1)
        )

        if layout.has_marker[i]:
            (left, top), (right, bottom) = self.marker_bounds()
            tile = self.sheet.field.tile
            for index in self.marker_tiles:
                row, col = divmod(index, self.sheet.field.columns)
                u, v = col * tile.width_dots, row * tile.height_dots
                dots[v : v + tile.height_dots, u : u + tile.width_dots] = 255
            dots[top:bottom, left:right] = cv.aruco.generateImageMarker(
                layout.dictionary, i, int(right - left)
            )

        return dots

    def build(self, layout):
        """Generate tables in wire order (pp. 23–24). Never reseed between stages."""
        field = self.sheet.field
        tile = field.tile
        if (
            tile.rows != tile.columns
            or tile.rows % 2
            or self.checker_side_cells % 2
            or not 0 < self.checker_side_cells < tile.rows
            or self.pilot_count <= 0
            or min(field.columns, field.rows) < 4
            or field.columns % 2
            or field.rows % 2
            or not 0 <= self.profile_id <= 255
            or layout.fields > 250
            or not 1 <= self.codeword_count <= 256
            or self.packet_overhead != HEADER.size + DIGEST_BYTES
            or self.header_tile in self.marker_tiles
            or not 0 <= self.header_tile < field.columns * field.rows
            or self.default_format not in self.supported_formats
        ):
            raise ValueError("Unsupported FF3 geometry or identifier")
        layout.dictionary = cv.aruco.getPredefinedDictionary(self.marker_dictionary)
        layout.magic = self.magic
        layout.checker_half_cells = self.checker_side_cells // 2
        layout.headers = [divmod(self.header_tile, field.columns)]
        rows, cols = np.divmod(np.arange(layout.fields), self.sheet.columns)
        layout.has_marker = (rows + cols) % 2 == 0
        regular = [
            j
            for j in range(field.rows * field.columns)
            if j != self.header_tile and j not in self.marker_tiles
        ]
        order = regular + list(self.marker_tiles)
        layout.data_tiles_per_field = np.where(
            layout.has_marker, len(regular), len(order)
        )
        layout.data_tile_count = len(order)
        layout.active = (
            np.arange(layout.data_tile_count) < layout.data_tiles_per_field[:, None]
        )
        layout.tiles = np.divmod(order, field.columns)
        rng = np.random.default_rng(self.seed)
        self._cell_tables(layout, rng)
        total_bits = int(layout.active.sum()) * layout.bits
        layout.N, remainder = divmod(total_bits, self.codeword_count)
        if (
            remainder
            or not self.packet_overhead * 8 < layout.K < layout.N
            or layout.K % 8
        ):
            raise ValueError("Invalid FF3 codeword dimensions")
        self.correction.initialize(layout, rng)
        layout.bit_permutation = rng.permutation(layout.N)
        layout.whitening_mask = rng.integers(0, 2, layout.N, dtype=np.uint8)

    def _cell_tables(self, layout, rng):
        """Exclude the central checker. Generate all 35 rows even in marked fields.

        Each row starts with known pilots followed by encoded bits. Convert
        tile-local indices to flat field indices for vectorized sampling.
        """
        side, half = layout.tile_side_cells, layout.checker_half_cells
        mid = side // 2
        cells = np.ones((side, side), bool)
        cells[mid - half : mid + half, mid - half : mid + half] = False
        offsets = np.flatnonzero(cells)
        if len(offsets) < 512 or len(offsets) <= self.pilot_count:
            raise ValueError("Tile too small for header or pilots")
        layout.header_copy_positions = rng.permutation(offsets)[:512].reshape(2, 256)
        positions = rng.permuted(
            np.broadcast_to(offsets, (layout.data_tile_count, len(offsets))), axis=1
        )
        y, x = layout.tiles
        indices = (
            (y[:, None] * side + positions // side) * layout.shape[1]
            + x[:, None] * side
            + positions % side
        )
        layout.pilot_count = self.pilot_count
        layout.pilot_positions = indices[:, : self.pilot_count].ravel()
        layout.data_cell_positions = indices[:, self.pilot_count :].ravel()
        layout.bits = len(offsets) - self.pilot_count
        layout.pilot_bits = rng.integers(
            0, 2, (layout.fields, len(layout.pilot_positions), 1), dtype="B"
        )

    def marker_bounds(self):
        """Fit six square ArUco modules and a one-module quiet zone on each side."""
        f = self.sheet.field
        edge = 2 * min(f.tile.width_dots, f.tile.height_dots) // 8 * 6
        centre = np.array([f.width_dots, f.height_dots]) // 2
        return centre - edge // 2, centre + edge // 2

    def fixed_label_bits(self):
        # Magic, version, profile, field, page counters and high size bits.
        return np.r_[0:64, 160:192, 192 : 224 - self.page_capacity_bytes.bit_length()]

    def packet(self, layout, k, data):
        """Bind each padded fragment to its index and the entire sheet (pp. 21–22)."""
        head = HEADER.pack(self.magic, layout.name.encode(), k, len(data), digest(data))
        part = data[k * layout.chunk : (k + 1) * layout.chunk].ljust(
            layout.chunk, b"\0"
        )
        return head + part + digest(head + part)

    def unpack(self, layout, k, raw):
        if len(raw) != layout.K // 8 or digest(raw[:-32]) != raw[-32:]:
            raise Unreadable("PANEL_DIGEST")
        magic, name, i, size, sha = HEADER.unpack_from(raw)
        if (
            magic != self.magic
            or name not in [fmt.encode() for fmt in self.supported_formats]
            or k != i
            or size > self.page_capacity_bytes
        ):
            raise Unreadable("HEADER")
        return (
            name,
            k,
            (size, sha),
            raw[HEADER.size : -32][: max(0, size - k * layout.chunk)],
        )

    def label(self, layout, i, doc, size):
        """Repeat the sheet identity in each field with a field-specific CRC (p. 22)."""
        prefix = PREFIX.pack(self.magic, 1, self.profile_id, i, 0, doc, 1, 1, size)
        return prefix + struct.pack(">I", zlib.crc32(prefix))

    def identity(self, layout, i, b):
        doc, size = b[8:20], int.from_bytes(b[24:28], "big")
        if size > self.page_capacity_bytes or b != self.label(layout, i, doc, size):
            raise Unreadable("IDENTITY")
        return doc, size

    def caption(self, layout, im, data, caption, title):
        draw = ImageDraw.Draw(im)
        draw.fontmode = "1"
        font = ImageFont.load_default(size=66)
        size, identifier = layout.archive.print_metadata(data)
        if title:
            # Reserve the middle 2100 dots between the two technical labels.
            for points in (88, 80, 72, 64):
                label_font = ImageFont.load_default(size=points)
                if draw.textlength(title, font=label_font) <= 2100:
                    break
            draw.text(
                (self.sheet.width_dots // 2, 187),
                title,
                font=label_font,
                fill=0,
                anchor="mm",
            )
        draw.text(
            (self.sheet.origin_dots[0], 144),
            f"OPTAR2    /    {self.name}      {size:,} B".replace(",", " "),
            font=font,
            fill=0,
        )
        draw.text(
            (self.sheet.width_dots - self.sheet.origin_dots[0] - 1, 144),
            f"{identifier.hex().upper()}      {caption}",
            font=font,
            fill=0,
            anchor="ra",
        )


FF3_64X = FF3Profile(
    name="FF3-64X",
    profile_id=11,
    sheet=SHEET,
    codeword_count=8,
    information_bits=200880,
    packet_overhead=HEADER.size + DIGEST_BYTES,
    correction=RepeatAccumulate(banks=3),
    default_format="F64M",
    supported_formats=("F64X", "F64M"),
)
