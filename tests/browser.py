"""Run with Playwright Chromium and three PNG scans of one archive."""

import sys
import threading
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "web"), **kwargs)

    def log_message(self, *args):
        pass


def run(expected, paths):
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server,
        sync_playwright() as pw,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch()
        page = browser.new_page(viewport=dict(width=390, height=844))
        page.on("pageerror", lambda e: print(e, flush=True))
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        page.wait_for_selector("#open:enabled", timeout=12000)
        page.wait_for_function(
            "document.querySelector('#offline').textContent==='Offline ready'"
        )
        page.evaluate("""async () => {
            const archive = new Archive();
            const sheet = new Uint8Array(200264);
            const v = new DataView(sheet.buffer);
            sheet[0]=1; sheet[45]=1; sheet[46]=97;
            v.setUint16(1,1); v.setUint16(3,2); v.setUint32(9,200218);
            await archive.add(sheet,false);
            for(const offset of [13,47]) {
                const bad=sheet.slice(); bad[offset]^=1;
                let rejected=false;
                try {await archive.add(bad,false);} catch {rejected=true;}
                if(!rejected) throw Error("Failed to reject mismatched sheet");
            }
        }""")
        page.context.set_offline(True)
        page.reload()
        for i in [2, 0, 2, 1]:
            page.wait_for_selector("#open:enabled")
            page.set_input_files("#series", paths[i])
            page.wait_for_selector("#next:visible,#download:visible", timeout=60000)
            print(page.inner_text("#info"), page.inner_text("#pages"), flush=True)
            assert not page.locator("#info[data-error]").count()
            if i != 1:
                assert "Missing:" in page.inner_text("#pages")
                assert page.is_hidden("#download")
                page.click("#next")
        with page.expect_download() as download:
            page.click("#download")
        assert download.value.suggested_filename == expected.name
        assert download.value.path().read_bytes() == expected.read_bytes()
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2:])
