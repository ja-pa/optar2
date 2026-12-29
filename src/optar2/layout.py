import numpy as np
import cv2 as cv
import struct, zlib, hashlib
from copy import copy
from PIL import Image, ImageDraw, ImageFont
from dataclasses import dataclass


class Unreadable(ValueError):
    pass


BASE = np.float32([320, 268])
DICT = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_250)


@dataclass(frozen=True)
class Spec:
    dx: int
    dy: int
    rate: float  # percent
    channels: int = 1


HEADER = struct.Struct(">4s4sBI32s")
OVERHEAD = HEADER.size + 32


def digest(data):
    return hashlib.sha256(data).digest()


PREFIX = struct.Struct(">4sBBBB12sHHI")


class Layout:
    def init_code(self, rng, count, rate, *, information_bits=None):
        self.K = (
            int(self.N * rate // 800) * 8
            if information_bits is None
            else information_bits
        )
        if self.K % 8 or not OVERHEAD * 8 < self.K < self.N:
            raise ValueError("invalid information length")
        self.chunk = self.K // 8 - OVERHEAD
        self.limit = count * self.chunk
        # A systematic repeat-accumulate code. Each variable feeds three
        # checks. Partition each permutation into a separate bank of checks.
        m = self.N - self.K
        counts = np.diff(np.linspace(0, m, 4, dtype=int))
        degrees = np.concatenate(
            [np.diff(np.linspace(0, self.K, r + 1, dtype=int)) for r in counts]
        )
        self.starts = np.r_[0, np.cumsum(degrees)].astype("i")
        self.edges = np.concatenate([rng.permutation(self.K) for _ in range(3)]).astype(
            "i"
        )
        self.perm = rng.permutation(self.N)
        self.whiten = rng.integers(0, 2, self.N, dtype=np.uint8)

    def packet(self, k, data):
        head = HEADER.pack(self.magic, self.name.encode(), k, len(data), digest(data))
        part = data[k * self.chunk : (k + 1) * self.chunk].ljust(self.chunk, b"\0")
        return head + part + digest(head + part)

    def codeword(self, k, data):
        bits = np.unpackbits(np.frombuffer(self.packet(k, data), np.uint8))
        sums = np.bitwise_xor.reduceat(bits[self.edges], self.starts[:-1])
        code = np.r_[bits, np.bitwise_xor.accumulate(sums)]
        return code[self.perm] ^ self.whiten

    def unpack(self, k, raw):
        if len(raw) != self.K // 8 or digest(raw[:-32]) != raw[-32:]:
            raise Unreadable("PANEL_DIGEST")
        magic, name, i, size, sha = HEADER.unpack_from(raw)
        if (
            magic != self.magic
            or name not in (b"F64X", b"F64M")
            or k != i
            or size > self.limit
        ):
            raise Unreadable("HEADER")
        return (
            name,
            k,
            (size, sha),
            raw[HEADER.size : -32][: max(0, size - k * self.chunk)],
        )

    def label(self, i, doc, size):
        prefix = PREFIX.pack(self.magic, 1, self.id, i, 0, doc, 1, 1, size)
        return prefix + struct.pack(">I", zlib.crc32(prefix))

    def identity(self, i, b):
        doc, size = b[8:20], int.from_bytes(b[24:28], "big")
        if size > self.limit or b != self.label(i, doc, size):
            raise Unreadable("IDENTITY")
        return doc, size

    magic = b"OF03"
    dx = dy = 3
    headers = [(1, 2)]
    stripes = ()

    def __init__(self, profile):

        if profile != "FF3-64X":
            raise ValueError(profile)
        self.profile = profile
        self.id = 11
        self.name = "F64M"
        self.side = t = 24
        self.half = h = 3
        self.field_size = t * 18
        self.cols = 4320 // self.field_size
        self.fields = self.cols * (6480 // self.field_size)
        self.shape = (6 * t, 6 * t)
        r, c = np.divmod(np.arange(self.fields), self.cols)

        self.marked = (r + c) % 2 == 0
        self.counts = np.where(self.marked, 31, 35)
        self.D = int(max(self.counts))
        self.active = np.arange(self.D) < self.counts[:, None]
        rng = np.random.default_rng(20261230 + self.id)
        cells = np.ones((t, t), bool)
        mid = t // 2
        cells[mid - h : mid + h, mid - h : mid + h] = False
        offsets = np.flatnonzero(cells)
        self.copies = rng.permutation(offsets)[:512].reshape(2, 256)
        mask = np.ones((6, 6), bool)
        mask[1, 2] = False
        mask[2:4, 2:4] = False
        order = np.r_[np.flatnonzero(mask), 14, 15, 20, 21][: self.D]
        self.tiles = y, x = np.divmod(order, 6)
        positions = rng.permuted(
            np.broadcast_to(offsets, (self.D, len(offsets))), axis=1
        )
        pos = (y[:, None] * t + positions // t) * 6 * t + x[:, None] * t + positions % t
        self.pilot_count = n = 32
        self.pilots = pos[:, :n].ravel()
        self.slots = pos[:, n:].ravel()
        self.pilot_bits = rng.integers(
            0, 2, (self.fields, len(self.pilots), 1), dtype="B"
        )

        self.bits = 508
        self.N, remainder = divmod(int(self.active.sum()) * self.bits, 8)
        if remainder:
            raise ValueError("incomplete interleave")
        self.spec = Spec(3, 3, 20088000 / self.N)
        self.init_code(rng, 8, self.spec.rate, information_bits=200880)

    def origin(self, i):
        return BASE + np.float32([i % self.cols, i // self.cols]) * self.field_size

    def marker(self, i):
        a, b = self.marker_bounds()
        return self.origin(i) + np.float32([[a, a], [b, a], [b, b], [a, b]])

    def marker_bounds(self):
        # Integral 6x6 marker modules and at least one white module around it.
        edge = self.side * 6 // 8 * 6
        return (self.field_size - edge) // 2, (self.field_size + edge) // 2

    def tile_view(self, grid):
        return grid.reshape(6, self.side, 6, self.side).transpose(0, 2, 1, 3)

    def field(self, i):
        if self.counts[i] == self.D:
            return self
        p = copy(self)
        p.D = int(self.counts[i])
        p.tiles = tuple(v[: p.D] for v in self.tiles)
        p.pilots = self.pilots[: p.D * self.pilot_count]
        p.pilot_bits = self.pilot_bits[:, : len(p.pilots)]
        p.slots = self.slots.reshape(self.D, -1)[: p.D].ravel()
        return p

    def words(self, values):
        return np.ascontiguousarray(values[self.active].reshape(-1, 8).T)

    def sheet(self, data, caption="1 / 1", *, title=None):
        if len(data) > self.limit:
            raise ValueError("capacity")
        doc = digest(data)[:12]
        raw = np.stack([self.codeword(i, data) for i in range(8)]).T.reshape(
            -1, self.bits
        )
        page = np.full((7016, 4961), 255, "B")
        start = 0
        for i in range(self.fields):
            p = self.field(i)
            a = np.zeros(self.shape, "B")
            a.ravel()[p.pilots] = p.pilot_bits[i].ravel()
            block = raw[start : start + p.D]
            start += p.D
            a.ravel()[p.slots] = block.ravel()
            tiles = p.tile_view(a)
            bits = np.unpackbits(np.frombuffer(p.label(i, doc, len(data)), "B"))
            for header in self.headers:
                tiles[header][np.divmod(self.copies, self.side)] = bits
            m, h = self.side // 2, self.half
            tiles[:, :, m - h : m, m - h : m] = tiles[:, :, m : m + h, m : m + h] = 1
            dots = ((1 - a) * 255).repeat(self.dy, 0).repeat(self.dx, 1)
            if self.marked[i]:
                lo, hi = self.marker_bounds()
                dots[6 * self.side : 12 * self.side, 6 * self.side : 12 * self.side] = (
                    255
                )
                dots[lo:hi, lo:hi] = cv.aruco.generateImageMarker(DICT, i, hi - lo)
            x, y = map(int, self.origin(i))
            page[y : y + self.field_size, x : x + self.field_size] = dots
        im = Image.fromarray(page)
        draw = ImageDraw.Draw(im)
        draw.fontmode = "1"
        font = ImageFont.load_default(size=66)
        size = int.from_bytes(data[5:13], "big") if self.name == "F64M" else len(data)
        identifier = data[13:18] if self.name == "F64M" else doc[:5]
        if title:
            # Reserve the middle 2100 dots between the two technical labels.
            for points in (88, 80, 72, 64):
                label_font = ImageFont.load_default(size=points)
                if draw.textlength(title, font=label_font) <= 2100:
                    break
            draw.text((2480, 187), title, font=label_font, fill=0, anchor="mm")
        draw.text(
            (320, 144),
            f"OPTAR2    /    {self.profile}      {size:,} B".replace(",", " "),
            font=font,
            fill=0,
        )
        draw.text(
            (4640, 144),
            f"{identifier.hex().upper()}      {caption}",
            font=font,
            fill=0,
            anchor="ra",
        )
        return im


def assemble(parts, count=4):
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
