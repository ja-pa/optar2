"""Profile independence and archival compatibility checks."""

from dataclasses import replace

import pytest

from optar2 import decode, encode
from optar2.format import join, pages, parse
from optar2.layout import Layout
from optar2.profiles import FF3_64X


def test_rectangular_roundtrip(tmp_path):
    profile = FF3_64X.variant(
        name="Test",
        profile_id=12,
        cell_width_dots=2,
        cell_height_dots=3,
        information_bits=200856,
    )
    source = tmp_path / "input.bin"
    source.write_bytes(b"rectangular")
    (image,) = encode(source, tmp_path / "page.png", profile=profile)
    assert decode(image, profile=profile) == (source.name, source.read_bytes())
    assert profile.page_capacity_bytes == 200240
    payload = bytes(profile.page_capacity_bytes)
    chunks = [raw for _, _, raw in pages(payload, "test", True, profile=profile)]
    assert len(chunks[0]) == profile.page_capacity_bytes
    assert join(parse(raw, profile=profile) for raw in chunks) == ("test", payload)


def test_published_id():
    with pytest.raises(ValueError, match="new name"):
        Layout(replace(FF3_64X, seed=1))
    with pytest.raises(ValueError, match="new profile ID"):
        Layout(replace(FF3_64X, name="Experimental"))
    with pytest.raises(ValueError, match="Unknown"):
        Layout("Unknown")


def test_geometry_and_capacity():
    sheet = FF3_64X.sheet
    assert sheet.field.width_dots == 432
    assert sheet.field.tile.cell_count == 576
    with pytest.raises(ValueError, match="outside paper"):
        replace(sheet, columns=20)
    with pytest.raises(ValueError, match="dimensions"):
        Layout(replace(FF3_64X, name="Invalid", profile_id=12, information_bits=0))
