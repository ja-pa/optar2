# Optar2

Store a file on paper and recover it from scans or photographs. Optar2 uses
FF3-64X, a monochrome grid with alignment markers and error correction.
A sheet holds about 200 kB. For larger files, print a numbered set of A4 sheets.

**[Open the web reader](https://ja-pa.github.io/optar2/)** ·
[Download the printable A4 sample](docs/FF3-64X-sample.pdf) ·
[User guide](docs/USER_GUIDE.md)

<p align="center">
  <a href="docs/FF3-64X-sample.pdf"><img src="docs/images/ff3-64x-a4.png" width="40%" alt="A4 print preview with the FF3-64X grid, alignment markers and hello.txt title"></a>
  <a href="docs/images/reader-scan.png"><img src="docs/images/reader-scan.png" width="26%" alt="Camera scan in progress with the coverage bar and guidance to move right"></a>
  <a href="docs/images/reader-verified.png"><img src="docs/images/reader-verified.png" width="26%" alt="Reader showing all eight blocks verified and hello.txt ready to save"></a>
</p>

**Try a paper round trip.** Print the sample PDF at 100% on A4. Open the
reader on your phone, tap **Camera preview**, allow camera access and tap
**Start scan**. Follow the white frame across the sheet. Once the reader
verifies the file, tap **Save verified file** to recover `hello.txt` (138 bytes).
Use the PDF for printing. The image above is a reduced preview.

**Keep the original until you have tested a complete recovery from paper.**
The format does not encrypt data or authenticate the sender.

## Try it locally

Use Python 3.12 and pipx from this directory. The CLI targets Linux and Windows.
Local validation covers Ubuntu in WSL2. Native Windows remains unverified.

```sh
pipx install .
optar2 encode README.md -o example.png
optar2 decode example.png -o restored.md
optar2 encode README.md -o example.pdf
```

Print the PDF at actual size on A4. For a larger archive and its later recovery:

```sh
optar2 encode backup.zip -o backup.pdf --split --title "Family photos 2025"
optar2 decode "scans/*.png" -o restored.zip
```

The optional title appears on every sheet and uses no data capacity.
Each PDF contains one sheet. Scan each sheet to an image. Input order is
irrelevant. Without `-o`, recovery uses the embedded filename in the current
directory. Existing files are never replaced.

## Python API

In a virtual environment run `python -m pip install .`.

```python
from optar2 import encode, decode

paths = encode("README.md", "sheet.png")
name, content = decode(paths)
assert name == "README.md"
```

The Python decoder uses NumPy for LDPC and OpenCV for image processing.
The mobile reader uses separate WebAssembly code with SIMD and Web Workers.

## Read on a phone

**[Open the Optar2 reader in Chrome](https://ja-pa.github.io/optar2/)**.
For live scanning, open this HTTPS page, select **Camera preview** and
allow camera access. Wait for **Offline ready** before disconnecting.
Images are processed on your device.

### Single-file reader

Save [optar2-reader.html](https://ja-pa.github.io/optar2/optar2-reader.html)
to the phone and open the saved file in Chrome.
Once **Offline ready** appears, choose **Camera preview** or **Load images**.
No server, Python installation or internet connection is needed on the phone.
Android file providers can restrict camera access. Expand **Device check**
to see the URL scheme, camera API availability and browser version. An
available camera API still requires permission. If the preview fails, take
photos with the phone's camera app and load them together for each sheet.

To create the file locally, build the web reader below, then run
`python web/portable.py`. The output is `dist/optar2-reader.html`. The first
packaging run downloads and verifies js-sha256 0.11.1 (MIT) for use when
Web Crypto is unavailable. The HTML embeds all resources and uses gzip
via DecompressionStream. Use a recent Chrome version.

### Hosted reader

Build from the repository root in an activated Ubuntu Python environment.
The first build needs internet access to obtain the pinned OpenCV.js bundle.

```sh
python -m pip install . ziglang==0.14.1
bash web/build.sh
python -m http.server 8000 --bind 127.0.0.1 --directory web
```

Open [the local reader](http://127.0.0.1:8000/) on the same machine.
For a phone, serve the built `web/` directory, including `vendor/`, over HTTPS.
Wait for **Offline ready** before disconnecting. Camera frames and files stay
in the browser. Closing the tab discards unfinished recovery.

## Documentation

- [Printing, scanning and recovery](docs/USER_GUIDE.md)
- [FF3-64X format and test vectors](docs/SPECIFICATION.md)
- [Czech research paper](docs/OPTAR2-FF3-64X.pdf) with a legacy test sheet on
  page 37 and the F64M extension on page 38.

## Local checks

Use Ubuntu WSL2 and Python 3.12. Install Poppler for the PDF round trip.

```sh
python -m pip install -e ".[test]"
python -m pytest -q
ruff check --select E9,F src tests web/tables.py
```

Run `python examples/roundtrip.py` with Poppler to simulate three scans from PDFs.

For offline Chromium verification, install Playwright and its Chromium
browser, build the reader, then run `python tests/browser.py backup.bin 1.png 2.png 3.png`
with a three-sheet archive and its ordered scans. The test replays 3, 1, 3, 2
and checks the download against the original. Build outputs are ignored by Git.
