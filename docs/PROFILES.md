# Optical profiles

The Python encoder and decoder default to FF3-64X. Published profiles are
registered in [profiles](../src/optar2/profiles/__init__.py). Each incompatible
print design needs its own name and unused one-byte ID. Keep old profiles
available to recover existing sheets. The browser reader has separate C and
JavaScript implementations and currently supports FF3-64X only.

## Experiment with rectangular cells

Run this example in a directory containing a small file named `input.bin`.
Use the same profile at both ends. The decoder needs the geometry before
it can read the field IDs.

```python
from optar2 import decode, encode
from optar2.profiles import FF3_64X

experiment = FF3_64X.variant(
    name="Lab-2x3",
    profile_id=12,
    cell_width_dots=2,
    cell_height_dots=3,
)
paths = encode("input.bin", "experiment.png", profile=experiment)
name, data = decode(paths, profile=experiment)
```

This changes the printed width and preserves the 10 × 15 grid and capacity.
Larger cells can exceed the paper boundaries. To change the grid, use
`dataclasses.replace` on the nested geometry and review the code dimensions.
The number of active tiles times the data bits per tile must divide evenly
among codewords. Each word must fit its byte-aligned information bits and
leave enough parity checks to split evenly among the configured LDPC banks.

## Map from the paper to the code

The [English](OPTAR2-FF3-64X-EN.pdf) and [Czech](OPTAR2-FF3-64X.pdf)
editions share page numbers. The glossary on pages 37–39 links each term
to its explanation.

| Pages | Implementation | Responsibility |
| --- | --- | --- |
| 4 | [geometry.py](../src/optar2/geometry.py) | A print dot is one raster step. Cell dimensions use dots, Tile dimensions use cells, Field dimensions use tiles and Sheet dimensions give the paper raster and field grid. |
| 19–27 | [ff3_64x.py](../src/optar2/profiles/ff3_64x.py) | Print geometry, binary field headers, packet integrity, ordered tables, markers and captions |
| 23–25 | [coding](../src/optar2/coding/) | Parity graph, bit permutation, masking and interleaving |
| 25–27 | [layout.py](../src/optar2/layout.py) | Compile tables once, map encoded bits onto the sheet and reverse the mapping for soft measurements |
| 28–34 | [vision](../src/optar2/vision/) and [decoder.py](../src/optar2/decoder.py) | Detect markers, measure cells, fuse views and recover verified packets |
| 35–36, 41 | [formats](../src/optar2/formats/) and [format.py](../src/optar2/format.py) | F64X test vectors and printable `abc` sheet |
| 40 | [formats](../src/optar2/formats/) and [format.py](../src/optar2/format.py) | F64M adds a filename and multi-sheet assembly. |

## Add a profile

For a compatible family of experiments, define a variant in a new module
under `profiles/` and add it to `PROFILES` for CLI selection. For a different
wire format implement [OpticalProfile](../src/optar2/profile.py). The shared
layout expects a rectangular binary grid and a fixed number of bits per
active data tile. Override the field renderer and locator together for new
markers. Pair each bit transformation with its inverse. Reader thresholds
can evolve independently from the print specification.

FF3-64X consumes one deterministic random stream, seeded with 20261241.
Changing the order of shuffles, even for unused tiles, can make existing
sheets unreadable. Run `python -m pytest -q` locally. Keep both original
grid hashes in `tests/test_archive.py` and add an independent vector for
each new published profile. A synthetic PNG round trip alone cannot
establish compatibility or predict camera performance.
