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

The default optical profile is `FF3-64X`. Both Python functions accept
`profile=` and both CLI commands accept `--profile FF3-64X`.
See [Optical profiles](docs/PROFILES.md) for a rectangular-cell example,
the print specification and compatibility tests.

## Read on a phone

**[Open Optar2 on GitHub Pages](https://ja-pa.github.io/optar2/)** in Chrome.
Tap **Camera preview**, allow camera access, then tap **Start scan**.
Images stay on your phone. Once **Offline ready** appears, you can
disconnect and keep scanning in the same tab.

Opening a saved HTML file from Android's file manager can block camera
access even when the reader says **Offline ready**.

### Hosted reader

For a local network without internet access, run the reader on a computer
connected to the same Wi-Fi as the phone. [Caddy](https://caddyserver.com/docs/automatic-https#local-https)
automatically issues and renews an HTTPS certificate for the computer's LAN
address. The phone needs to trust your local certificate authority (CA) once.

While online, install [Caddy 2](https://caddyserver.com/docs/install) and
build the reader from the repository root in an Ubuntu Python environment.

```sh
python -m pip install . ziglang==0.14.1
bash web/build.sh
```

1. Replace `192.168.1.20` with the computer's reachable LAN address and
   start Caddy from the repository root. This step works without internet.

   ```sh
   OPTAR_HOST=192.168.1.20 caddy run --config Caddyfile
   ```

2. On first use, transfer only the public root certificate from your
   computer to the phone over a trusted connection. On Linux, the file is
   `${XDG_DATA_HOME:-$HOME/.local/share}/caddy/pki/authorities/local/root.crt`.
   In Android Settings, search for **Install a certificate** and select
   **CA certificate**. Trust only a CA you control. Keep its private key
   on the server and remove the CA from the phone when no longer needed.
3. Open `https://192.168.1.20:8443/` in Chrome using the same address.
   If Chrome shows a certificate warning, check the address and CA installation
   before continuing. Keep the tab open until you save the recovered file.

## Documentation

- [Printing, scanning and recovery](docs/USER_GUIDE.md)
- [FF3-64X format and test vectors](docs/SPECIFICATION.md)
- Research paper and implementation guide
  ([English PDF](docs/OPTAR2-FF3-64X-EN.pdf) · [České PDF](docs/OPTAR2-FF3-64X.pdf)).
  Both editions include a bilingual glossary (pp. 37–39), the F64M multi-sheet
  extension (p. 40) and an F64X test sheet (p. 41). Print only page 41 at
  actual size on A4 to test recovery of the three bytes `abc`.
- [Optical profiles and code map](docs/PROFILES.md)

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
