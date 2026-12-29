"""Phase 6D live demo verifier: AI status, 1 Compare Both INC-042, 1 chatbot reply, quota tracking, 403 blocks, secret scan."""

from __future__ import annotations

import json
import secrets
import time

import httpx

BASE = "http://127.0.0.1:8090/api/v1"


def main() -> None:
    out: dict = {"blocks": {}, "secret_leaked": False}
    with httpx.Client(timeout=60.0) as c:
        # 1. AI status check
        ai_st = c.get(f"{BASE}/ai/status?refresh=true").json()
        out["ai_status"] = {
            "ai_enabled": ai_st.get("ai_enabled"),
            "ollama_reachable": (ai_st.get("ollama") or {}).get("reachable"),
            "ollama_model": (ai_st.get("ollama") or {}).get("configured_model"),
            "groq_enabled": (ai_st.get("groq") or {}).get("enabled"),
            "groq_reachable": (ai_st.get("groq") or {}).get("reachable"),
            "groq_model": (ai_st.get("groq") or {}).get("configured_model"),
            "rag_ready": (ai_st.get("rag") or {}).get("ready"),
            "rag_chunks": (ai_st.get("rag") or {}).get("chunk_count"),
        }
        if "gsk_" in json.dumps(ai_st):
            out["secret_leaked"] = True

        # 2. Guest session + initial quota
        g = c.post(f"{BASE}/sessions", json={"mode": "guest"}).json()
        gh = {"Authorization": f"Bearer {g['access_token']}"}
        out["quota_before"] = c.get(f"{BASE}/ai/demo-quota", headers=gh).json()

        # 3. Verify all 403 blocks remain enforced
        out["blocks"]["register"] = c.post(f"{BASE}/sessions/register", json={"login": "x@example.com", "password": "Password!1234"}).status_code
        out["blocks"]["password_login"] = c.post(f"{BASE}/sessions", json={"mode": "login", "login": "alice@tracepilot.demo", "password": "x"}).status_code
        out["blocks"]["monitoring"] = c.get(f"{BASE}/monitoring/health", headers=gh).status_code
        out["blocks"]["rag_reindex"] = c.post(f"{BASE}/ai/rag/reindex").status_code
        out["blocks"]["private_upload"] = c.post(
            f"{BASE}/cases",
            headers=gh,
            data={"service": "svc", "start": "2026-12-28T10:00:00Z", "end": "2026-12-28T10:05:00Z"},
            files={"log_file": ("p.jsonl", b'{"ts":"2026-12-28T10:01:00Z","service":"svc","attempt_id":"1","status":500}\n', "application/jsonl")},
        ).status_code

        # 4. Run 1 single Compare Both INC-042 investigation (real Groq + Ollama)
        rc = c.post(
            f"{BASE}/cases",
            headers={**gh, "Idempotency-Key": f"p6d-cmp-{secrets.token_hex(4)}"},
            data={"sample_id": "INC-042", "include_pcap": "true", "ai_provider": "compare"},
        )
        assert rc.status_code == 202, rc.text
        cid = rc.json()["id"]
        term = {}
        for _ in range(90):
            term = c.get(f"{BASE}/cases/{cid}", headers=gh).json()
            if term.get("state") in ("completed", "failed"):
                break
            time.sleep(1.0)

        rep = c.get(f"{BASE}/cases/{cid}/report", headers=gh).json()
        if "gsk_" in json.dumps(rep):
            out["secret_leaked"] = True
        out["compare_inc042"] = {
            "case_id": cid,
            "state": term.get("state"),
            "classification": rep.get("classification"),
            "mode": rep.get("mode"),
            "fallback_reason": rep.get("fallback_reason"),
            "agent_count": len(rep.get("agent_trace") or []),
            "anomaly_severity": (rep.get("anomaly_summary") or {}).get("severity"),
            "anomaly_model": (rep.get("anomaly_summary") or {}).get("model_version"),
            "rag_source": (rep.get("rag_context") or {}).get("source"),
            "runs": [
                {
                    "provider": r.get("provider"),
                    "model": r.get("model"),
                    "verified": r.get("verified"),
                    "latency_ms": r.get("latency_ms"),
                    "total_tokens": (r.get("usage") or {}).get("total_tokens"),
                    "error": r.get("error"),
                }
                for r in (rep.get("ai_runs") or [])
            ],
        }

        # 5. Live AI chatbot follow-up (Auto -> fast Groq)
        rchat = c.post(
            f"{BASE}/cases/{cid}/questions",
            headers=gh,
            json={"question": "What caused this incident and which evidence proves it?", "provider": "auto"},
        )
        chat_d = rchat.json()
        if "gsk_" in json.dumps(chat_d):
            out["secret_leaked"] = True
        out["chatbot"] = {
            "status": rchat.status_code,
            "provider": chat_d.get("provider"),
            "model": chat_d.get("model"),
            "mode": chat_d.get("mode"),
            "latency_ms": chat_d.get("latency_ms"),
            "rag_source": chat_d.get("rag_source"),
            "cited_evidence": chat_d.get("cited_evidence_ids"),
            "cited_guides": chat_d.get("cited_guide_refs"),
            "answer_preview": (chat_d.get("answer") or "")[:180],
        }

        # 6. Quota after Compare Both (2 calls) + Chatbot (1 call)
        out["quota_after"] = c.get(f"{BASE}/ai/demo-quota", headers=gh).json()

        # 7. Probe existing Cloudflare Quick Tunnel URL (without restarting it!)
        try:
            rt = c.get("https://lenders-manufactured-eastern-bare.trycloudflare.com/api/v1/ai/status", timeout=10.0)
            out["public_tunnel"] = {"status": rt.status_code, "reachable": rt.status_code == 200}
        except Exception as exc:
            out["public_tunnel"] = {"reachable": False, "error": type(exc).__name__}

    print(json.dumps(out, indent=2))
    assert not out["secret_leaked"], "SECRET LEAKED!"
    assert all(v == 403 for v in out["blocks"].values()), out["blocks"]


if __name__ == "__main__":
    main()
