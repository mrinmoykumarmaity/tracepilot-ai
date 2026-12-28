"""Playwright headless Chromium E2E test suite for TracePilot (no Chrome DevTools MCP required).

Tests against the live running app at http://127.0.0.1:5173:
- Desktop workspace + live AI provider status bar
- AI & RAG Settings screen + live ChromaDB semantic search
- User registration flow
- INC-042 with Compare Both (Groq + Ollama side-by-side + 8-agent LangGraph + tracepilot_dual)
- 10:01 minute filter + E02 evidence inspection
- Incident AI chatbot + DB persistence verification
- Real browser PDF download event (%PDF verification)
- Custom private JSONL file upload (confirming Ollama-only lock)
- Mobile (390x844) layout overflow check + slide-over Evidence Inspector drawer
- Case History deletion + confirmation modal
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_URL = os.getenv("TRACEPILOT_BASE_URL", "http://localhost:8081")
SHOTS_DIR = Path(__file__).resolve().parent / "screenshots"


def run_e2e() -> dict:
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    console_errors: list[str] = []
    page_errors: list[str] = []
    results: dict = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        page = context.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        # 1. Workspace desktop
        page.goto(BASE_URL, wait_until="networkidle")
        page.wait_for_selector("text=Try sample incident", timeout=15000)
        page.wait_for_selector("text=ChromaDB RAG", timeout=15000)
        assert page.get_by_role("button", name="Try sample incident", exact=True).is_visible()
        assert page.get_by_role("button", name="New investigation", exact=True).is_visible()
        # Wait for live provider status fetch
        page.wait_for_timeout(3500)
        page.screenshot(path=str(SHOTS_DIR / "01_workspace_desktop.png"), full_page=True)
        results["workspace_loaded"] = True

        # 2. AI & RAG Settings + semantic search
        page.get_by_role("button", name="AI & RAG Settings", exact=True).click()
        page.wait_for_selector("text=Runbook Semantic Search (ChromaDB)", timeout=10000)
        page.get_by_role("button", name="Search").click()
        page.wait_for_selector("text=R01:v1:s2", timeout=15000)
        page.screenshot(path=str(SHOTS_DIR / "02_ai_settings.png"), full_page=True)
        results["ai_settings_rag_search"] = True

        # 3. Registration flow
        page.get_by_role("button", name="Sign In", exact=True).first.click()
        page.get_by_role("button", name="Register", exact=True).click()
        email = f"e2e-{int(time.time())}@tracepilot.test"
        page.get_by_label("Email").fill(email)
        page.get_by_label(re.compile(r"Password")).fill("E2EPassword!2026")
        page.get_by_role("button", name="Create account", exact=True).click()
        page.wait_for_selector(f"text={email}", timeout=10000)
        results["registration_and_login"] = email

        # 4. Run INC-042 with Compare Both
        page.locator("#workspace-provider-select").select_option("compare")
        page.get_by_role("button", name="Try sample incident", exact=True).click()
        page.wait_for_selector("text=Primary Diagnosis", timeout=60000)
        page.wait_for_selector("text=Side-by-Side AI Provider Comparison", timeout=15000)
        page.wait_for_selector("text=LangGraph Multi-Agent Workflow", timeout=10000)
        body_txt = page.locator("body").inner_text()
        assert "200" in body_txt and "150" in body_txt and "50" in body_txt and "75%" in body_txt
        assert "rate_limit" in body_txt
        assert "tracepilot_dual" in body_txt

        # Filter to 10:01 minute
        page.get_by_role("button", name="10:01 (36/40)").click()
        page.wait_for_timeout(800)
        filtered_txt = page.locator("section[aria-label='Incident counts']").inner_text()
        assert "40" in filtered_txt and "36" in filtered_txt and "4" in filtered_txt

        # Click E02 evidence card
        page.get_by_role("button", name="E02").first.click()
        page.wait_for_timeout(300)
        detail_txt = page.locator("body").inner_text()
        assert "a-058" in detail_txt and "retry_after_s" in detail_txt and "30" in detail_txt
        page.screenshot(path=str(SHOTS_DIR / "03_inc042_desktop.png"), full_page=True)
        results["inc042_compare_and_filter"] = True

        # 5. Incident AI Chatbot (Ask & confirm persisted in SQL DB)
        case_id = page.locator("h1").first.inner_text().strip()
        page.get_by_label("Ask a follow-up question about this incident").fill(
            "What caused the failures and what should I check next?"
        )
        page.get_by_role("button", name="Submit question").click()
        page.wait_for_selector("text=rag:chroma", timeout=45000)
        results["chatbot_answered"] = True

        # Verify DB persistence via API using browser's localStorage JWT
        token = page.evaluate("() => JSON.parse(localStorage.getItem('tracepilot_session_v1')).access_token")
        msgs_resp = page.evaluate(
            """async ({url, token}) => {
                const r = await fetch(url, {headers: {Authorization: 'Bearer ' + token}});
                return {status: r.status, data: await r.json()};
            }""",
            {"url": f"{BASE_URL}/api/v1/cases/{case_id}/messages", "token": token},
        )
        assert msgs_resp["status"] == 200 and len(msgs_resp["data"]["messages"]) == 2
        results["chatbot_persisted_count"] = len(msgs_resp["data"]["messages"])

        # 6. PDF download
        with page.expect_download(timeout=20000) as dl_info:
            page.get_by_role("button", name="Download PDF").click()
        download = dl_info.value
        pdf_path = Path(tempfile.gettempdir()) / download.suggested_filename
        download.save_as(str(pdf_path))
        pdf_bytes = pdf_path.read_bytes()
        assert pdf_bytes.startswith(b"%PDF") and len(pdf_bytes) > 3000
        results["pdf_download_bytes"] = len(pdf_bytes)

        # 7. Mobile responsiveness (390x844) + slide-over Evidence Drawer
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(400)
        overflow = page.evaluate("() => ({scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth})")
        results["mobile_overflow_px"] = max(0, overflow["scrollW"] - overflow["innerW"])
        page.screenshot(path=str(SHOTS_DIR / "04_inc042_mobile.png"), full_page=False)
        page.get_by_role("button", name="E02").first.click()
        page.wait_for_selector("role=dialog[name='Evidence E02 details']", timeout=5000)
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOTS_DIR / "05_mobile_drawer.png"), full_page=False)
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        results["mobile_drawer_ok"] = True

        # Back to desktop for upload & delete checks
        page.set_viewport_size({"width": 1440, "height": 900})

        # 8. Custom private JSONL file upload (confirm Ollama lock!)
        page.get_by_role("button", name="New Investigation", exact=True).first.click()
        page.wait_for_selector("text=Ollama Local Only (Never sent to Groq)", timeout=10000)
        assert page.locator("#upload-provider-select").is_disabled()
        tmp_log = Path(tempfile.mkdtemp()) / "custom_upload.jsonl"
        lines = [
            json.dumps({"ts": f"2026-12-28T10:00:{i*5:02d}Z", "service": "support-bot", "attempt_id": f"u-{i}", "status": 401})
            for i in range(5)
        ] + [
            json.dumps({"ts": "2026-12-28T10:01:05Z", "service": "support-bot", "attempt_id": "u-ok", "status": 200})
        ]
        tmp_log.write_text("\n".join(lines) + "\n", encoding="utf-8")
        page.locator("input[type='file']").first.set_input_files(str(tmp_log))
        page.get_by_role("button", name="Start investigation", exact=True).click()
        page.wait_for_selector("text=Primary Diagnosis", timeout=60000)
        up_txt = page.locator("body").inner_text()
        assert "auth_rejected" in up_txt
        upload_case_id = page.locator("h1").first.inner_text().strip()
        results["private_upload_ok"] = upload_case_id

        # 8.5 Analytics & ML Evaluation page (desktop + mobile)
        page.get_by_role("button", name="Analytics", exact=True).first.click()
        page.wait_for_selector("text=Analytics & ML Evaluation", timeout=15000)
        page.wait_for_selector("text=Classification Confusion Matrix", timeout=15000)
        page.wait_for_selector("text=Anomaly Detection Evaluation", timeout=15000)
        page.wait_for_timeout(1200)
        page.screenshot(path=str(SHOTS_DIR / "06_analytics_desktop.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(400)
        a_ov = page.evaluate("() => ({scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth})")
        results["analytics_mobile_overflow_px"] = max(0, a_ov["scrollW"] - a_ov["innerW"])
        page.screenshot(path=str(SHOTS_DIR / "07_analytics_mobile.png"), full_page=False)
        page.set_viewport_size({"width": 1440, "height": 900})
        results["analytics_page_ok"] = True

        # 8.75 System Health page (desktop + mobile)
        page.get_by_role("button", name="System Health", exact=True).first.click()
        page.wait_for_selector("text=System Health & Reliability", timeout=15000)
        page.wait_for_selector("text=Queue Depth", timeout=15000)
        page.wait_for_selector("text=Disk Space", timeout=15000)
        page.wait_for_timeout(800)
        page.screenshot(path=str(SHOTS_DIR / "08_system_health_desktop.png"), full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(400)
        sh_ov = page.evaluate("() => ({scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth})")
        results["system_health_mobile_overflow_px"] = max(0, sh_ov["scrollW"] - sh_ov["innerW"])
        page.screenshot(path=str(SHOTS_DIR / "09_system_health_mobile.png"), full_page=False)
        page.set_viewport_size({"width": 1440, "height": 900})
        results["system_health_page_ok"] = True

        # 9. Case History & Deletion
        page.get_by_role("button", name="Case History", exact=True).first.click()
        page.wait_for_selector(f"text={case_id}", timeout=10000)
        page.get_by_role("button", name=f"Delete {case_id}").click()
        page.get_by_role("button", name="Delete case", exact=True).click()
        page.wait_for_timeout(1200)
        assert page.locator(f"text={case_id}").count() == 0
        # Also clean up uploaded case
        page.get_by_role("button", name="Case History", exact=True).first.click()
        page.wait_for_selector(f"text={upload_case_id}", timeout=10000)
        page.get_by_role("button", name=f"Delete {upload_case_id}").click()
        page.get_by_role("button", name="Delete case", exact=True).click()
        page.wait_for_timeout(1000)
        results["delete_verified"] = True

        browser.close()

    results["console_errors"] = console_errors
    results["page_errors"] = page_errors
    print(json.dumps(results, indent=2))
    assert len(page_errors) == 0, f"Page errors: {page_errors}"
    return results


if __name__ == "__main__":
    run_e2e()
