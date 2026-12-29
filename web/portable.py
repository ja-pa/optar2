"""Package the built reader as a single offline HTML file. Python 3.12."""

import base64
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile
from urllib.request import urlopen

WEB = Path(__file__).resolve().parent
VENDOR = WEB / "vendor"
OUTPUT = WEB.parent / "dist" / "optar2-reader.html"
SHA_PACKAGE = "https://registry.npmjs.org/js-sha256/-/js-sha256-0.11.1.tgz"
INTEGRITY = "o6WSo/LUvY2uC4j7mO50a2ms7E/EAdbP0swigLV+nzHKTTaYnaLIWJ02VdXrsJX0vGedDESQnLsOekr94ryfjg=="


def fallback():
    # Some Android document providers do not expose Web Crypto.
    cache = VENDOR / "js-sha256-0.11.1.tgz"
    if cache.exists():
        data = cache.read_bytes()
    else:
        with urlopen(SHA_PACKAGE, timeout=30) as response:
            data = response.read()
    if hashlib.sha512(data).digest() != base64.b64decode(INTEGRITY):
        raise ValueError("Unexpected js-sha256 package contents")
    if not cache.exists():
        cache.write_bytes(data)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as pkg:
        license_text = pkg.extractfile("package/LICENSE.txt").read().decode()
        script = pkg.extractfile("package/build/sha256.min.js").read().decode()
    return (
        f"/* js-sha256 0.11.1\n{license_text}\n*/\n{script}\n"
        + """
function portableHash(bytes) {
  return self.crypto?.subtle ? crypto.subtle.digest("SHA-256", bytes)
                             : self.sha256.arrayBuffer(bytes);
}
"""
    )


def source(name):
    return (WEB / name).read_text(encoding="utf-8")


def pack(data):
    return base64.b64encode(gzip.compress(data, compresslevel=6, mtime=0)).decode()


def replace(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError(f"Check portable bundle entry point: {old}")
    return text.replace(old, new)


def build():
    hashes = fallback()
    reader = replace(
        source("reader.js"), 'new Worker("ldpc.js?v=7")', "new Worker(ldpcURL)"
    )
    reader = replace(reader, 'crypto.subtle.digest("SHA-256", ', "portableHash(")
    helper = json.dumps(source("ldpc.js"))
    worker = replace(source("worker.js"), 'importScripts("vendor/cv.js");', "")
    worker = replace(worker, 'importScripts("reader.js?v=9");', "")
    combined = "\n;\n".join(
        [
            source("vendor/cv.js"),
            hashes,
            "const ldpcURL = URL.createObjectURL(new Blob(["
            + helper
            + '],{type:"text/javascript"}));',
            reader,
            worker,
        ]
    )
    assets = {
        name: pack((VENDOR / name).read_bytes())
        for name in ("format.bin", "decoder.wasm", "reader.wasm", "reader-simd.wasm")
    }
    assets["worker"] = pack(combined.encode())

    app = replace(
        source("read.js"), 'new Worker("worker.js?v=9")', "new Worker(workerURL)", 2
    )
    start = app.index('if ("serviceWorker" in navigator) {')
    end = app.index("let files,", start)
    app = app[:start] + '$("#offline").textContent = "Offline ready";\n' + app[end:]
    start = app.index("async function asset(path)")
    end = app.index("const [candidate, format]", start)
    app = app[:start] + app[end:]
    app = replace(
        app,
        'fail("Camera unavailable. " + e.message);',
        'fail("Camera unavailable. " + e.name + ": " + e.message);',
        2,
    )
    app = replace(
        app,
        "camera.disabled = false;\n    return;\n  }\n  if (r.batch)",
        """camera.disabled = !hasCamera;
    if (!hasCamera) info.textContent = "Chrome did not expose a camera here. Use Load images.";
    return;
  }
  if (r.batch)""",
    )
    archive = replace(
        source("archive.js"), 'crypto.subtle.digest("SHA-256", ', "portableHash("
    )
    code = (
        hashes
        + "\n(async () => {\n"
        + source("portable.js")
        + "\n"
        + archive
        + "\n"
        + app
        + """
})().catch(error => {
  document.querySelector("#offline").textContent = "Startup failed";
  document.querySelector("#info").textContent = error.name + ": " + error.message;
});
"""
    )
    if "</script" in code.lower():
        raise ValueError("Unexpected script end tag")
    html = replace(
        source("index.html"),
        '<link rel="stylesheet" href="live.css?v=11">',
        "<style>" + source("live.css") + "</style>",
    )
    html = replace(
        html,
        "</header>",
        """</header>
<noscript>Open this file directly in Chrome with JavaScript enabled.</noscript>
<details><summary>Device check</summary><p id="deviceCheck">Waiting for JavaScript. If this text stays visible, open the file in Chrome.</p></details>""",
    )
    scripts = (
        '<script type="application/json" id="assets">'
        + json.dumps(assets)
        + "</script>\n<script>"
        + code
        + "</script>"
    )
    html = replace(
        html,
        '<script src="archive.js"></script><script src="read.js?v=11"></script>',
        scripts,
    )
    if re.search(r"<(?:script|link)\s+(?:src|href)=", html):
        raise ValueError("External resource in portable reader")
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(html, encoding="utf-8", newline="\n")
    print(OUTPUT, OUTPUT.stat().st_size, "bytes")


if __name__ == "__main__":
    build()
