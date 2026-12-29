from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = sys.argv[1]


def main() -> None:
    console_errors: list[str] = []
    page_errors: list[str] = []
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        pg = ctx.new_page()
        pg.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: page_errors.append(str(e)))

        pg.goto(URL, wait_until="networkidle", timeout=30000)
        pg.wait_for_selector("text=Investigate application incidents with AI and evidence.", timeout=15000)
        pg.get_by_role("button", name="Try Live Demo", exact=True).click()
        pg.wait_for_selector("text=Primary Diagnosis", timeout=45000)
        assert pg.get_by_role("button", name="System Health", exact=True).count() == 0

        with pg.expect_download(timeout=25000) as dl_info:
            pg.get_by_role("button", name="Download PDF").click()
        dl = dl_info.value
        pdf_path = Path(tempfile.gettempdir()) / dl.suggested_filename
        dl.save_as(str(pdf_path))
        pdf_bytes = pdf_path.read_bytes()
        assert pdf_bytes.startswith(b"%PDF") and len(pdf_bytes) > 3000

        pg.set_viewport_size({"width": 390, "height": 844})
        pg.wait_for_timeout(400)
        ov = pg.evaluate("() => ({scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth})")
        mobile_ov = max(0, ov["scrollW"] - ov["innerW"])
        b.close()

    res = {
        "public_url": URL,
        "landing_and_demo_ok": True,
        "system_health_hidden": True,
        "pdf_download_bytes": len(pdf_bytes),
        "mobile_overflow_px": mobile_ov,
        "console_errors": console_errors,
        "page_errors": page_errors,
    }
    print(json.dumps(res, indent=2))
    assert mobile_ov == 0 and len(page_errors) == 0


if __name__ == "__main__":
    main()
