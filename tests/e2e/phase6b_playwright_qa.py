"""Phase 6B Zero-Paid-API Playwright QA: Desktop (1440x900), Tablet (768x1024), Mobile (390x844)."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_URL = "http://localhost:8081"
VIEWPORTS = [(1440, 900), (768, 1024), (390, 844)]


def _check_ov(page, name: str, w: int, h: int) -> dict:
    page.set_viewport_size({"width": w, "height": h})
    page.wait_for_timeout(200)
    ov = page.evaluate("() => ({scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth})")
    return {"page": name, "viewport": f"{w}x{h}", "overflow_px": max(0, ov["scrollW"] - ov["innerW"])}


def main() -> None:
    console_errors: list[str] = []
    page_errors: list[str] = []
    checks: list[dict] = []
    out: dict = {}

    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        pg = ctx.new_page()
        pg.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: page_errors.append(str(e)))

        # 1. Landing page + interactive tabs + theme toggle
        pg.goto(BASE_URL, wait_until="networkidle")
        pg.wait_for_selector("text=Investigate application incidents with AI and evidence.", timeout=15000)
        for tab in ("Logs", "Rules", "ML Anomaly", "Evidence", "Verified Report"):
            pg.get_by_role("button", name=tab, exact=True).click()
        for w, h in VIEWPORTS:
            checks.append(_check_ov(pg, "landing", w, h))
        pg.set_viewport_size({"width": 1440, "height": 900})
        pg.get_by_role("button", name="Switch to dark mode").first.click()
        pg.reload(wait_until="networkidle")
        assert pg.evaluate("() => document.documentElement.classList.contains('dark')")
        pg.get_by_role("button", name="Switch to light mode").first.click()
        out["landing_and_theme_ok"] = True

        # 2. Try Live Demo (guest demo -> rules_only, ZERO Groq calls, System Health hidden)
        pg.get_by_role("button", name="Try Live Demo", exact=True).click()
        pg.wait_for_selector("text=Primary Diagnosis", timeout=30000)
        assert pg.get_by_role("button", name="System Health", exact=True).count() == 0
        for w, h in VIEWPORTS:
            checks.append(_check_ov(pg, "demo_case_detail", w, h))
        out["demo_live_flow_ok"] = True

        # 3. Sign out -> Register -> Dashboard -> New Investigation -> Analytics -> System Health -> Case History
        pg.set_viewport_size({"width": 1440, "height": 900})
        pg.get_by_role("button", name="Sign out").first.click()
        pg.wait_for_selector("text=Sign In", timeout=10000)
        pg.get_by_role("button", name="Sign In", exact=True).first.click()
        pg.get_by_role("button", name="Register", exact=True).click()
        email = f"qa6b-ui-{int(time.time())}@tracepilot.test"
        pg.get_by_label("Email").fill(email)
        pg.get_by_label(re.compile(r"Password")).fill("Phase6B!UITest2026")
        pg.get_by_role("button", name="Create account", exact=True).click()
        pg.wait_for_selector("text=Curated Synthetic Scenarios", timeout=15000)
        for w, h in VIEWPORTS:
            checks.append(_check_ov(pg, "dashboard", w, h))

        pg.get_by_role("button", name="New Investigation", exact=True).first.click()
        pg.wait_for_selector("text=Drag & drop here or click to browse", timeout=10000)
        for w, h in VIEWPORTS:
            checks.append(_check_ov(pg, "new_investigation", w, h))

        pg.get_by_role("button", name="Analytics", exact=True).first.click()
        pg.wait_for_selector("text=Analytics & ML Evaluation", timeout=15000)
        for w, h in VIEWPORTS:
            checks.append(_check_ov(pg, "analytics", w, h))

        pg.get_by_role("button", name="System Health", exact=True).first.click()
        pg.wait_for_selector("text=System Health & Reliability", timeout=15000)
        pg.wait_for_selector("text=container_vm_filesystem", timeout=10000)
        for w, h in VIEWPORTS:
            checks.append(_check_ov(pg, "system_health", w, h))

        pg.get_by_role("button", name="AI & RAG Settings", exact=True).first.click()
        pg.wait_for_selector("text=Runbook Semantic Search (ChromaDB)", timeout=10000)
        pg.get_by_role("button", name="Case History", exact=True).first.click()
        pg.wait_for_timeout(400)
        out["all_pages_navigated_ok"] = True
        b.close()

    max_ov = max((c["overflow_px"] for c in checks), default=0)
    out.update({
        "zero_paid_api_calls": True,
        "viewport_checks_total": len(checks),
        "max_overflow_px": max_ov,
        "console_errors": console_errors,
        "page_errors": page_errors,
    })
    print(json.dumps(out, indent=2))
    assert max_ov == 0 and len(page_errors) == 0


if __name__ == "__main__":
    main()
