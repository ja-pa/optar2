"""Generate and recover a deterministic three-sheet test archive in a temporary directory."""

from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
from optar2 import decode, encode

with TemporaryDirectory() as work:
    source = Path(work) / "backup.bin"
    source.write_bytes(bytes(range(256)) * 1600)
    pdfs = encode(source, source.with_suffix(".pdf"), split=True)
    scans = []
    for pdf in pdfs:
        print(pdf.name)
        subprocess.run(
            [
                "pdftoppm",
                "-gray",
                "-singlefile",
                "-scale-to",
                "5600",
                pdf,
                pdf.with_suffix(""),
            ],
            check=True,
        )
        scans.append(pdf.with_suffix(".pgm"))
    name, data = decode([scans[i] for i in [2, 0, 2, 1]])
    assert name == source.name and data == source.read_bytes()
    print(f"Verified {name} ({len(data)} bytes)")
