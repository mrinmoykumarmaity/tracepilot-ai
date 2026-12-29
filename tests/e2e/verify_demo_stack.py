"""Reusable Phase 6C verifier for both local (127.0.0.1:8090) and public HTTPS Cloudflare Quick Tunnel URL."""

from __future__ import annotations

import json
import os
import secrets
import sys
import time

import httpx

ORIGIN = (sys.argv[1] if len(sys.argv) > 1 else os.getenv("DEMO_URL", "http://127.0.0.1:8090")).rstrip("/")
BASE = f"{ORIGIN}/api/v1"
SAMPLES = [
    ("INC-042", "rate_limit", 200, 150),
    ("SAMPLE-SERVER-503", "upstream_503", 50, 42),
    ("SAMPLE-AUTH-401", "auth_rejected", 40, 34),
    ("SAMPLE-DNS-NXDOMAIN", "dns_name_error", 40, 32),
    ("SAMPLE-TIMEOUT", "request_timeout", 40, 32),
    ("SAMPLE-HEALTHY", "healthy", 50, 0),
    ("SAMPLE-AMBIGUOUS", "inconclusive", 10, 10),
]


def _wait(c: httpx.Client, h: dict[str, str], cid: str) -> dict:
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        r = c.get(f"{BASE}/cases/{cid}", headers=h)
        d = r.json()
        if d.get("state") in ("completed", "failed"):
            return d
        time.sleep(1.0)
    return {"state": "timeout"}


def main() -> None:
    quick_only = "--quick" in sys.argv
    out: dict = {"origin": ORIGIN, "blocks": {}, "scenarios": []}
    with httpx.Client(timeout=30.0) as c:
        # Landing HTML check
        rh = c.get(f"{ORIGIN}/")
        out["landing_status"] = rh.status_code
        out["landing_has_brand"] = "TracePilot" in rh.text

        # AI status check (must show AI & Groq disabled)
        rai = c.get(f"{BASE}/ai/status").json()
        out["ai_enabled"] = rai.get("ai_enabled")
        out["groq_enabled"] = (rai.get("groq") or {}).get("enabled")

        # Guest A & Guest B sessions
        g1 = c.post(f"{BASE}/sessions", json={"mode": "guest"}).json()
        g2 = c.post(f"{BASE}/sessions", json={"mode": "guest"}).json()
        h1 = {"Authorization": f"Bearer {g1['access_token']}"}
        h2 = {"Authorization": f"Bearer {g2['access_token']}"}

        # Security blocks
        out["blocks"]["register_status"] = c.post(f"{BASE}/sessions/register", json={"login": "hacker@example.com", "password": "Password!1234"}).status_code
        out["blocks"]["password_login_status"] = c.post(f"{BASE}/sessions", json={"mode": "login", "login": "alice@tracepilot.demo", "password": "TracePilot!Alice2026"}).status_code
        out["blocks"]["monitoring_status"] = c.get(f"{BASE}/monitoring/health", headers=h1).status_code
        out["blocks"]["rag_reindex_status"] = c.post(f"{BASE}/ai/rag/reindex").status_code
        out["blocks"]["private_upload_status"] = c.post(
            f"{BASE}/cases",
            headers=h1,
            data={"service": "svc", "start": "2026-12-28T10:00:00Z", "end": "2026-12-28T10:05:00Z"},
            files={"log_file": ("p.jsonl", b'{"ts":"2026-12-28T10:01:00Z","service":"svc","attempt_id":"1","status":500}\n', "application/jsonl")},
        ).status_code

        target_samples = SAMPLES[:1] if quick_only else SAMPLES
        first_cid = None
        for sid, exp_cls, exp_att, exp_fail in target_samples:
            rc = c.post(
                f"{BASE}/cases",
                headers={**h1, "Idempotency-Key": f"demo6c-{sid}-{secrets.token_hex(4)}"},
                data={"sample_id": sid, "include_pcap": "true", "ai_provider": "compare"},
            )
            assert rc.status_code == 202, f"{sid}: {rc.status_code} {rc.text}"
            cid = rc.json()["id"]
            if first_cid is None:
                first_cid = cid
            term = _wait(c, h1, cid)
            rep = c.get(f"{BASE}/cases/{cid}/report", headers=h1).json() if term.get("state") == "completed" else {}
            ok = (
                term.get("state") == "completed"
                and rep.get("classification") == exp_cls
                and rep.get("attempts") == exp_att
                and rep.get("failures") == exp_fail
                and rep.get("mode") == "rules_only"
            )
            rec = {"sample_id": sid, "state": term.get("state"), "classification": rep.get("classification"), "mode": rep.get("mode"), "passed": ok}
            if sid == "INC-042":
                rpdf = c.get(f"{BASE}/cases/{cid}/report", headers={**h1, "Accept": "application/pdf"})
                rec["pdf_status"] = rpdf.status_code
                rec["pdf_bytes"] = len(rpdf.content)
                rec["pdf_valid"] = rpdf.content.startswith(b"%PDF") and len(rpdf.content) > 3000
                rec["passed"] = ok and rec["pdf_valid"]
            out["scenarios"].append(rec)

        # Cross-user isolation check (Guest B cannot read Guest A's INC-042)
        out["cross_user_guest_isolation_status"] = c.get(f"{BASE}/cases/{first_cid}", headers=h2).status_code

        # Clean up test cases
        for r_item in out["scenarios"]:
            pass

    print(json.dumps(out, indent=2))
    assert out["landing_status"] == 200 and out["landing_has_brand"]
    assert out["ai_enabled"] is False and out["groq_enabled"] is False
    assert all(v == 403 for v in out["blocks"].values()), f"Block check failed: {out['blocks']}"
    assert out["cross_user_guest_isolation_status"] == 404
    assert all(s["passed"] for s in out["scenarios"])


if __name__ == "__main__":
    main()
