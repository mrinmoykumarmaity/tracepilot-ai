"""Phase 6A Playwright E2E suite: Landing page, theme toggle, demo isolation, 6 viewports, and 12 screenshots.

Runs against live Docker stack (default http://localhost:8081). Uses synthetic data only.
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_URL = os.getenv("TRACEPILOT_BASE_URL", "http://localhost:8081")
SHOTS_DIR = Path(__file__).resolve().parent / "screenshots_phase6a"

VIEWPORTS = [
    (1920, 1080),
    (1440, 900),
    (1366, 768),
    (768, 1024),
    (390, 844),
    (360, 800),
]


def _check_overflow(page, label: str, width: int, height: int) -> dict:
    page.set_viewport_size({"width": width, "height": height})
    page.wait_for_timeout(250)
    ov = page.evaluate("() => ({scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth})")
    px = max(0, ov["scrollW"] - ov["innerW"])
    return {"page": label, "viewport": f"{width}x{height}", "overflow_px": px}


def run_phase6a_e2e() -> dict:
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    console_errors: list[str] = []
    page_errors: list[str] = []
    overflow_checks: list[dict] = []
    results: dict = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        page = context.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        # 1. Landing Page (light mode)
        page.goto(BASE_URL, wait_until="networkidle")
        page.wait_for_selector("text=Investigate application incidents with AI and evidence.", timeout=15000)
        page.wait_for_selector("text=Try Live Demo", timeout=10000)
        # Test interactive preview tabs
        page.get_by_role("button", name="ML Anomaly", exact=True).click()
        page.wait_for_selector("text=iforest-v1.2.0", timeout=5000)
        page.get_by_role("button", name="Evidence", exact=True).click()
        page.wait_for_selector("text=E02", timeout=5000)
        page.get_by_role("button", name="Rules", exact=True).click()
        page.screenshot(path=str(SHOTS_DIR / "01_landing_page.png"), full_page=True)
        results["landing_page_ok"] = True

        # Check landing page across all 6 viewports
        for w, h in VIEWPORTS:
            overflow_checks.append(_check_overflow(page, "landing", w, h))
        page.set_viewport_size({"width": 1440, "height": 900})

        # 2. Theme toggle persistence check (light -> dark -> reload -> light)
        page.get_by_role("button", name="Switch to dark mode").first.click()
        page.wait_for_timeout(250)
        assert page.evaluate("() => document.documentElement.classList.contains('dark')")
        page.reload(wait_until="networkidle")
        assert page.evaluate("() => document.documentElement.classList.contains('dark')")
        results["theme_persistence_ok"] = True
        page.get_by_role("button", name="Switch to light mode").first.click()
        page.wait_for_timeout(200)

        # 3. Login / Register screenshot
        page.get_by_role("button", name="Sign In", exact=True).first.click()
        page.wait_for_selector("text=Sign in to TracePilot", timeout=10000)
        page.screenshot(path=str(SHOTS_DIR / "02_login_register.png"), full_page=False)

        # Register fresh account for full authenticated flow
        page.get_by_role("button", name="Register", exact=True).click()
        email = f"p6a-{int(time.time())}@tracepilot.test"
        page.get_by_label("Email").fill(email)
        page.get_by_label(re.compile(r"Password")).fill("Phase6A!Test2026")
        page.get_by_role("button", name="Create account", exact=True).click()
        page.wait_for_selector("text=Curated Synthetic Scenarios", timeout=15000)
        page.wait_for_timeout(1200)

        # 4. Dashboard (light + mobile + dark screenshots)
        page.screenshot(path=str(SHOTS_DIR / "03_dashboard.png"), full_page=True)
        for w, h in VIEWPORTS:
            overflow_checks.append(_check_overflow(page, "dashboard", w, h))
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOTS_DIR / "11_mobile_dashboard.png"), full_page=False)

        page.set_viewport_size({"width": 1440, "height": 900})
        page.get_by_role("button", name="Switch to dark mode").first.click()
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOTS_DIR / "12_dark_mode.png"), full_page=True)
        page.get_by_role("button", name="Switch to light mode").first.click()
        page.wait_for_timeout(200)
        results["dashboard_ok"] = True

        # 5. Investigation Workspace (New Investigation drag-and-drop)
        page.get_by_role("button", name="New Investigation", exact=True).first.click()
        page.wait_for_selector("text=Drag & drop here or click to browse", timeout=10000)
        page.screenshot(path=str(SHOTS_DIR / "04_investigation_workspace.png"), full_page=True)
        results["new_investigation_ok"] = True

        # 6. Run INC-042 with Compare Both -> results, AI comparison, LangGraph workflow, chatbot
        page.get_by_role("button", name="Workspace", exact=True).first.click()
        page.wait_for_selector("#workspace-provider-select", timeout=10000)
        page.locator("#workspace-provider-select").select_option("compare")
        page.get_by_role("button", name="Try sample incident", exact=True).click()
        page.wait_for_selector("text=Primary Diagnosis", timeout=60000)
        page.wait_for_selector("text=Side-by-Side AI Provider Comparison", timeout=15000)
        page.wait_for_selector("text=LangGraph Multi-Agent Workflow", timeout=10000)
        page.screenshot(path=str(SHOTS_DIR / "05_investigation_results.png"), full_page=True)

        # Focused AI comparison screenshot
        comp = page.locator("text=Side-by-Side AI Provider Comparison").first
        comp.scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        page.screenshot(path=str(SHOTS_DIR / "06_ai_comparison.png"), full_page=False)

        # Focused LangGraph workflow screenshot
        lg = page.locator("text=LangGraph Multi-Agent Workflow").first
        lg.scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        page.screenshot(path=str(SHOTS_DIR / "07_langgraph_workflow.png"), full_page=False)

        # Incident AI Chatbot with Markdown + Copy button
        page.get_by_role("button", name="What caused this incident?").click()
        page.wait_for_selector("button[aria-label='Copy response']", timeout=45000)
        chat = page.locator("text=Incident AI Chatbot").first
        chat.scroll_into_view_if_needed()
        page.wait_for_timeout(250)
        page.screenshot(path=str(SHOTS_DIR / "08_ai_chatbot.png"), full_page=False)
        case_id = page.locator("h1").first.inner_text().strip()
        results["inc042_and_chatbot_ok"] = case_id

        # 7. Analytics page
        page.get_by_role("button", name="Analytics", exact=True).first.click()
        page.wait_for_selector("text=Analytics & ML Evaluation", timeout=15000)
        page.wait_for_timeout(1200)
        page.screenshot(path=str(SHOTS_DIR / "09_analytics.png"), full_page=True)
        for w, h in VIEWPORTS:
            overflow_checks.append(_check_overflow(page, "analytics", w, h))
        page.set_viewport_size({"width": 1440, "height": 900})
        results["analytics_ok"] = True

        # 8. System Health page
        page.get_by_role("button", name="System Health", exact=True).first.click()
        page.wait_for_selector("text=System Health & Reliability", timeout=15000)
        page.wait_for_selector("text=container_vm_filesystem", timeout=10000)
        page.wait_for_timeout(800)
        page.screenshot(path=str(SHOTS_DIR / "10_system_health.png"), full_page=True)
        results["system_health_ok"] = True

        # Clean up test case
        page.get_by_role("button", name="Case History", exact=True).first.click()
        page.wait_for_selector(f"text={case_id}", timeout=10000)
        page.get_by_role("button", name=f"Delete {case_id}").click()
        page.get_by_role("button", name="Delete case", exact=True).click()
        page.wait_for_timeout(800)

        # 9. Verify Demo Guest isolation in UI (no System Health nav link!)
        page.get_by_role("button", name="Sign out").first.click()
        page.wait_for_selector("text=Try Live Demo", timeout=10000)
        page.get_by_role("button", name="Try Live Demo", exact=True).click()
        page.wait_for_selector("text=Primary Diagnosis", timeout=45000)
        assert page.get_by_role("button", name="System Health", exact=True).count() == 0
        results["demo_guest_hides_system_health"] = True

        browser.close()

    max_overflow = max((c["overflow_px"] for c in overflow_checks), default=0)
    results["max_overflow_px"] = max_overflow
    results["overflow_checks"] = overflow_checks
    results["console_errors"] = console_errors
    results["page_errors"] = page_errors
    print(json.dumps(results, indent=2))
    assert len(page_errors) == 0, f"Page errors: {page_errors}"
    assert max_overflow == 0, f"Overflow detected: {[c for c in overflow_checks if c['overflow_px'] > 0]}"
    return results


if __name__ == "__main__":
    run_phase6a_e2e()
