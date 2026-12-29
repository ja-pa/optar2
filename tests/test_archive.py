from dataclasses import replace
from hashlib import sha256
import shutil
import subprocess
import numpy as np
from PIL import Image
import pytest
from optar2 import encode, decode
from optar2.format import parse, pages, join, HEADER, LIMIT
from optar2.layout import Layout
from optar2.ldpc import minsum


def test_limits():
    name = "p\u0159\u00edloha.bin"
    capacity = LIMIT - HEADER.size - len(name.encode())
    for size in [0, 1, capacity, capacity + 1, 2 * capacity + 1]:
        data = bytes(size)
        parts = [parse(raw) for _, _, raw in pages(data, name, True)]
        assert len(parts) == max(1, (size + capacity - 1) // capacity)
        assert join([*reversed(parts), parts[0]]) == (name, data)
    with pytest.raises(ValueError, match="split"):
        list(pages(data, name))
    with pytest.raises(ValueError, match="Missing pages: 2"):
        join(parts[::2])
    with pytest.raises(ValueError, match="Mixed"):
        join([parts[0], replace(parts[1], name="other")])
    with pytest.raises(ValueError, match="Conflicting"):
        join(parts + [replace(parts[0], payload=b"")])
    with pytest.raises(ValueError, match="SHA-256"):
        join(parts[:-1] + [replace(parts[-1], payload=b"x")])


@pytest.mark.parametrize(
    "bad", ["../p", "a/b", "a\\b", "nul.txt", "x" * 256, "a:stream", ""]
)
def test_names(bad):
    with pytest.raises(ValueError):
        list(pages(b"x", bad))


def test_reference(tmp_path):
    p = Layout("FF3-64X")
    p.name = "F64X"
    image = p.sheet(b"abc")
    grid = np.asarray(image)[269:6748:3, 321:4640:3] < 128
    assert (
        sha256(np.packbits(grid)).hexdigest()
        == "75c5388becb2401b9b18998ff0334ca5d0d563a43d3102a7c20156584fa40975"
    )
    path = tmp_path / "abc.png"
    image.save(path)
    assert decode(path) == ("ff3-recovered.bin", b"abc")
    llr = 6 - 12 * p.codeword(0, b"abc").astype("f")
    llr[0] *= -1
    assert minsum(p, llr) == p.packet(0, b"abc")


def test_single(tmp_path):
    source = tmp_path / "a.bin"
    source.write_bytes(b"\x00data\0")
    (path,) = encode(source, tmp_path / "a.png")
    with pytest.raises(FileExistsError):
        encode(source, path)
    photo = tmp_path / "rotated.jpg"
    with Image.open(path) as im:
        assert im.size == (4961, 7016)
        im.transpose(Image.Transpose.ROTATE_90).resize((5100, 3600)).save(
            photo, quality=92
        )
    assert decode(photo) == (source.name, source.read_bytes())
    blank = tmp_path / "blank.png"
    Image.new("L", (800, 900), 255).save(blank)
    with pytest.raises(ValueError):
        decode(blank)


@pytest.mark.skipif(not shutil.which("pdftoppm"), reason="Needs Poppler")
def test_pdf(tmp_path):
    source = tmp_path / "backup.bin"
    source.write_bytes(bytes(range(256)) * 1600)
    pdfs = encode(
        source, tmp_path / "backup.pdf", split=True, title="Family photos 2025"
    )
    assert [p.name for p in pdfs] == [f"backup-{i:03}.pdf" for i in range(1, 4)]
    for p in pdfs:
        subprocess.run(
            [
                "pdftoppm",
                "-scale-to",
                "5600",
                "-singlefile",
                "-gray",
                p,
                p.with_suffix(""),
            ],
            check=True,
        )
    a, b, c = [p.with_suffix(".pgm") for p in pdfs]
    assert decode([c, a, c, b]) == (source.name, source.read_bytes())


def test_metadata_vector():
    raw = next(pages(b"abc", "abc.txt"))[2]
    assert (
        sha256(raw).hexdigest()
        == "bf6f868fb239d522afbf09733875eb75efbbd8c89be253803fc6660b2706237f"
    )
    grid = np.asarray(Layout("FF3-64X").sheet(raw))[269:6748:3, 321:4640:3] < 128
    assert (
        sha256(np.packbits(grid)).hexdigest()
        == "d7c84e36996908c858eab2ad7fc9540a5b724a5de276a5299295984d818e7119"
    )
    with pytest.raises(ValueError):
        parse(next(pages(b"", "abc.txt"))[2][:-1])


@pytest.mark.parametrize("title", ["", "  ", "x" * 33, "line\nbreak", "\u0159"])
def test_invalid_title(tmp_path, title):
    with pytest.raises(ValueError, match="Title"):
        encode(tmp_path / "unused", tmp_path / "test.png", title=title)


def test_title_only_changes_header(tmp_path):
    source = tmp_path / "backup.zip"
    source.write_bytes(b"abc")
    (plain,) = encode(source, tmp_path / "plain.png")
    (titled,) = encode(source, tmp_path / "label.png", title="W" * 32)
    with Image.open(plain) as a, Image.open(titled) as b:
        from PIL import ImageChops

        x, y, right, bottom = ImageChops.difference(a, b).getbbox()
        assert 1430 <= x < right <= 3530
        assert 0 < y < bottom < 268
