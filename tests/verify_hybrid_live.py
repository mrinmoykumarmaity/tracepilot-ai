"""Live end-to-end verification of hybrid AI: Ollama, Groq, Compare Both, Auto, Fallback, Privacy, and Chatbot."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "shared", ROOT / "backend", ROOT / "worker"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.db import SessionLocal
from app_worker.ai_workflow import check_providers_status, run_explanation_workflow
from app_worker.qa import answer_case_question
from app_worker.rag import retrieve_runbook_sections
from tracepilot_shared.classifier import classify_incident
from tracepilot_shared.parser_log import parse_jsonl_file
from tracepilot_shared.parser_pcap import parse_classic_pcap
from tracepilot_shared.schemas import ReportVersions, VerifiedReport

print("=== PROVIDER STATUS ===")
print(json.dumps(check_providers_status(), indent=2))

ws = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
we = datetime(2026, 12, 28, 10, 5, 0, tzinfo=timezone.utc)
parsed = parse_jsonl_file(ROOT / "samples" / "data" / "inc_042.jsonl", ws, we, expected_service="support-bot")
pcap = parse_classic_pcap(ROOT / "samples" / "data" / "inc_042.pcap", peer_registry=parsed.peer_registry)
cls = classify_incident(parsed, ws, we, pcap=pcap)

db = SessionLocal()
guides, src = retrieve_runbook_sections(db, cls["classification"], "rate_limit HTTP 429 quota retry", top_k=3)
print("\n=== RAG RETRIEVAL ===")
print(json.dumps({"source": src, "refs": [(g["guide_ref"], g.get("similarity"), g.get("embedding_backend")) for g in guides]}))

facts = {
    "case_id": "INC-042",
    "service": "support-bot",
    "window_start": "2026-12-28T10:00:00Z",
    "window_end": "2026-12-28T10:05:00Z",
    "attempts": cls["attempts"],
    "failures": cls["failures"],
    "successes": cls["successes"],
    "failure_rate_pct": cls["failure_rate_pct"],
    "classification": cls["classification"],
    "first_affected_minute": cls["first_affected_minute"],
}

for mode in ("ollama", "groq", "compare"):
    print(f"\n=== LIVE WORKFLOW: {mode.upper()} ===")
    out = run_explanation_workflow(
        classification=cls["classification"],
        is_sample=True,
        permitted_facts=facts,
        evidence_items=cls["evidence"],
        retrieved_guides=guides,
        rules_finding=cls["finding"],
        rules_actions=cls["actions"],
        rules_limitations=cls["limitations"],
        ai_enabled=True,
        ai_provider=mode,
    )
    print(json.dumps({
        "mode": out["mode"],
        "provider": out["ai_provider"],
        "model": out["ai_model"],
        "latency_ms": out["ai_latency_ms"],
        "usage": out["ai_usage"].model_dump() if out["ai_usage"] else None,
        "fallback_reason": out["fallback_reason"],
        "finding": out["finding"],
        "root_cause": out["root_cause_explanation"],
        "runs": [
            {
                "provider": r.provider,
                "model": r.model,
                "verified": r.verified,
                "latency_ms": r.latency_ms,
                "usage": r.usage.model_dump() if r.usage else None,
                "error": r.error,
                "fallback_reason": r.fallback_reason,
                "evidence_ids": r.evidence_ids,
                "guide_refs": r.guide_refs,
            }
            for r in out["ai_runs"]
        ],
    }, indent=2))

rep = VerifiedReport(
    case_id="INC-042",
    service="support-bot",
    is_sample=True,
    sample_id="INC-042",
    window_start="2026-12-28T10:00:00Z",
    window_end="2026-12-28T10:05:00Z",
    classification=cls["classification"],
    classification_label=cls["classification_label"],
    mode="assisted",
    attempts=cls["attempts"],
    failures=cls["failures"],
    successes=cls["successes"],
    failure_rate_pct=cls["failure_rate_pct"],
    first_affected_minute=cls["first_affected_minute"],
    finding=cls["finding"],
    evidence=cls["evidence"],
    actions=cls["actions"],
    limitations=cls["limitations"],
    input_quality=cls["input_quality"],
    versions=ReportVersions(rules_version="rules-v1.0.0", prompt_version="prompt-v1.0.0", index_version="chroma", runbook_version="v1"),
    created_at="2026-12-28T10:06:00Z",
)

print("\n=== LIVE CHATBOT: COMPARE BOTH ===")
qa = answer_case_question(rep, "What caused the failures and what should I check first?", requested_provider="compare", db=db)
print(json.dumps({
    "mode": qa.mode,
    "provider": qa.provider,
    "model": qa.model,
    "rag_source": qa.rag_source,
    "latency_ms": qa.latency_ms,
    "usage": qa.usage.model_dump() if qa.usage else None,
    "variants": [
        {
            "provider": v.provider,
            "model": v.model,
            "mode": v.mode,
            "latency_ms": v.latency_ms,
            "usage": v.usage.model_dump() if v.usage else None,
            "answer": v.answer[:260],
            "cited_evidence_ids": v.cited_evidence_ids,
            "cited_guide_refs": v.cited_guide_refs,
            "fallback_reason": v.fallback_reason,
        }
        for v in qa.variants
    ],
}, indent=2))
db.close()
