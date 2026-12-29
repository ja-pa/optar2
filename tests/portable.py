"""Replay a three-sheet archive from a single HTML file without a server."""

from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright


def run(expected, paths):
    source = Path(__file__).resolve().parents[1] / "dist" / "optar2-reader.html"
    with TemporaryDirectory() as work, sync_playwright() as pw:
        html = Path(shutil.copy(source, work))
        browser = pw.chromium.launch()
        page = browser.new_page(offline=True, viewport={"width": 390, "height": 844})
        requests = []
        page.on("request", lambda r: requests.append(r.url))
        page.on("pageerror", lambda exc: print(exc, flush=True))
        # Exercise gallery recovery on devices missing both secure-context APIs.
        page.add_init_script("""
            Object.defineProperty(navigator, "mediaDevices", {value: undefined});
            Object.defineProperty(crypto, "subtle", {value: undefined});
        """)
        page.goto(html.as_uri())
        page.wait_for_selector("#open:enabled")
        assert page.is_disabled("#camera")
        assert "local JS" in page.text_content("#deviceCheck")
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
        with page.expect_download() as save:
            page.click("#download")
        assert save.value.suggested_filename == expected.name
        assert save.value.path().read_bytes() == expected.read_bytes()
        assert all(url == html.as_uri() or url.startswith("blob:") for url in requests)
        browser.close()


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2:])
