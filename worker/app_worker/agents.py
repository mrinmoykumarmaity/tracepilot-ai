"""Phase 3: 8-Agent LangGraph investigation workflow integrating tracepilot_dual with zero duplicate AI calls.

Agents (shared TypedDict state + structured Pydantic outputs):
1. Incident Investigation Agent  (incident_investigation) -> validates tracepilot_dual Facts & server Source enum
2. Log Analysis Agent            (log_analysis)
3. Network Analysis Agent        (network_analysis)
4. RAG Retrieval Agent           (rag_retrieval)
5. Root Cause Analysis Agent     (root_cause_analysis)    -> single pass per provider (zero duplicate LLM calls)
6. Recommendation Agent          (recommendation)
7. Evidence Verification Agent   (evidence_verification)
8. Report Generation Agent       (report_generation)

Privacy & single-pass invariants:
- `Source.BUILTIN_SAMPLE` is derived strictly server-side from DB + bundled sample manifest.
- Private uploaded logs (`Source.PRIVATE`) are ALWAYS routed strictly to local Ollama.
- Each selected provider is invoked ONCE per investigation (Compare Both = 1 Groq + 1 Ollama = 2 total,
  Auto/Groq = 1 Groq (+ 1 Ollama only on failure), Ollama/Private = 1 Ollama).
- `dual_router` summary mirrors `tracepilot_dual`'s typed output contract 1-to-1 with real metrics.
"""

from __future__ import annotations

import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional, TypedDict

from tracepilot_shared.constants import PROMPT_VERSION
from tracepilot_shared.schemas import (
    AgentTraceStep,
    DualRouterResult,
    EvidenceItem,
    ProviderRunResult,
    RAGContextSummary,
    RecommendedAction,
    TokenUsage,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tracepilot_dual import Facts, Source
from app_worker.ai_workflow import (
    HybridWorkflowState,
    _execute_single_provider,
    _resolve_route,
)

logger = logging.getLogger("tracepilot.agents")


class MultiAgentState(TypedDict, total=False):
    # Immutable deterministic inputs
    case_id: str
    service: str
    classification: str
    is_sample: bool
    verified_builtin_sample: bool
    requested_provider: str        # ollama | groq | auto | compare | disabled
    permitted_facts: dict[str, Any]
    evidence_items: list[EvidenceItem]
    retrieved_guides: list[dict]
    rag_source: str
    rules_finding: str
    rules_actions: list[RecommendedAction]
    rules_limitations: list[str]
    input_quality_dict: dict[str, Any]
    anomaly_summary_dict: Optional[dict[str, Any]]
    historical_comparison_dict: Optional[dict[str, Any]]
    # Config
    ai_enabled: bool
    ollama_base_url: str
    ollama_model: str
    groq_enabled: bool
    groq_api_key: str
    groq_model: str
    timeout_s: float
    budget_seconds: float
    # Inter-agent structured artifacts
    validated_facts: Optional[Facts]
    source_enum: Source
    effective_route: str
    log_summary: str
    network_summary: str
    rag_context: RAGContextSummary
    dual_router: Optional[DualRouterResult]
    provider_runs: list[ProviderRunResult]
    selected_run: Optional[ProviderRunResult]
    fallback_reason: Optional[str]
    approved_actions: list[RecommendedAction]
    mode: str
    final_finding: str
    final_root_cause: Optional[str]
    final_limitations: list[str]
    final_provider: str
    final_model: Optional[str]
    final_latency_ms: Optional[float]
    final_usage: Optional[TokenUsage]
    agent_trace: list[AgentTraceStep]


def _append_trace(state: MultiAgentState, step: AgentTraceStep) -> list[AgentTraceStep]:
    trace = list(state.get("agent_trace") or [])
    trace.append(step)
    return trace


def _build_dual_summary(
    facts: Optional[Facts],
    runs: list[ProviderRunResult],
    notice: Optional[str] = None,
    reason: Optional[str] = None,
    fallback_classification: str = "inconclusive",
) -> DualRouterResult:
    """Build tracepilot_dual-compatible result directly from single-pass provider runs (no duplicate calls)."""
    results = []
    for r in runs:
        entry: dict[str, Any] = {
            "provider": r.provider,
            "ok": r.verified,
            "model": r.model,
            "elapsed_ms": round(r.latency_ms) if r.latency_ms is not None else None,
        }
        if r.verified:
            entry["draft"] = (r.finding or "")[:500]
        else:
            entry["error"] = r.fallback_reason or r.error or "failed"
        results.append(entry)

    good = [r.provider for r in runs if r.verified]
    if len(good) == 2:
        mode = "compare"
    elif len(good) == 1:
        mode = good[0]
    else:
        mode = "rules_only"

    return DualRouterResult(
        mode=mode,
        classification=facts.classification if facts else fallback_classification,
        attempts=facts.attempts if facts else 0,
        failed=facts.failed if facts else 0,
        notice=notice,
        reason=reason,
        results=results,
    )


def _agent_incident_investigation(state: MultiAgentState) -> MultiAgentState:
    t0 = time.perf_counter()
    # Trust ONLY server-verified builtin sample flag — never client input
    is_trusted_sample = bool(state.get("verified_builtin_sample") and state.get("is_sample"))
    source_enum = Source.BUILTIN_SAMPLE if is_trusted_sample else Source.PRIVATE

    facts_dict = state.get("permitted_facts") or {}
    validated_facts: Optional[Facts] = None
    attempts = int(facts_dict.get("attempts", 0))
    failures = int(facts_dict.get("failures", 0))
    if attempts > 0:
        try:
            validated_facts = Facts(
                classification=state["classification"],
                attempts=attempts,
                failed=failures,
            )
        except ValueError as exc:
            logger.warning("tracepilot_dual Facts validation skipped: %s", exc)

    sub_state: HybridWorkflowState = {
        "ai_enabled": state.get("ai_enabled", False),
        "is_sample": is_trusted_sample,
        "requested_provider": state.get("requested_provider", "ollama"),
        "groq_enabled": state.get("groq_enabled", False),
        "groq_api_key": state.get("groq_api_key", ""),
    }
    route = _resolve_route(sub_state)
    fb = None
    if source_enum is Source.PRIVATE and state.get("requested_provider") in ("groq", "compare"):
        fb = "groq_blocked_for_private_data"

    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    step = AgentTraceStep(
        agent="Incident Investigation Agent",
        status="completed",
        duration_ms=ms,
        summary=f"Source={source_enum.value.upper()} · Route={route} · Class={state['classification']}",
        output_schema="tracepilot_dual.Facts",
    )
    return {
        **state,
        "validated_facts": validated_facts,
        "source_enum": source_enum,
        "effective_route": route,
        "fallback_reason": fb,
        "agent_trace": _append_trace(state, step),
    }


def _agent_log_analysis(state: MultiAgentState) -> MultiAgentState:
    t0 = time.perf_counter()
    iq = state.get("input_quality_dict") or {}
    facts = state.get("permitted_facts") or {}
    summary = (
        f"Accepted {iq.get('accepted_rows', facts.get('attempts', 0))} rows "
        f"(skipped={iq.get('skipped_lines', 0)}, duplicates={iq.get('duplicate_rows', 0)}, "
        f"conflicts={iq.get('conflicting_duplicate_rows', 0)}); "
        f"{facts.get('failures', 0)}/{facts.get('attempts', 0)} failed ({facts.get('failure_rate_pct', 0)}%)."
    )
    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        **state,
        "log_summary": summary,
        "agent_trace": _append_trace(
            state,
            AgentTraceStep(
                agent="Log Analysis Agent",
                status="completed",
                duration_ms=ms,
                summary=summary,
                output_schema="InputQuality",
            ),
        ),
    }


def _agent_network_analysis(state: MultiAgentState) -> MultiAgentState:
    t0 = time.perf_counter()
    iq = state.get("input_quality_dict") or {}
    pcap_ev = next((e for e in state.get("evidence_items", []) if e.kind == "pcap_context"), None)
    if pcap_ev is not None:
        summary = f"Correlated {pcap_ev.ref} ({pcap_ev.event_ts}); encrypted HTTP status not inferred."
        status = "completed"
    elif iq.get("pcap_attached"):
        summary = f"PCAP inspected ({iq.get('pcap_packets_inspected', 0)} pkts); no unambiguous <=2s match."
        status = "completed"
    else:
        summary = "No PCAP attached; diagnosis relies strictly on application logs."
        status = "skipped"
    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        **state,
        "network_summary": summary,
        "agent_trace": _append_trace(
            state,
            AgentTraceStep(
                agent="Network Analysis Agent",
                status=status,
                duration_ms=ms,
                summary=summary,
                output_schema="EvidenceItem(pcap_context)",
            ),
        ),
    }


def _agent_anomaly_detection(state: MultiAgentState) -> MultiAgentState:
    """Phase 4 LangGraph node: records calibrated Isolation Forest anomaly analysis, severity, and historical delta."""
    t0 = time.perf_counter()
    anom = state.get("anomaly_summary_dict") or {}
    hist = state.get("historical_comparison_dict") or {}
    if not anom or not anom.get("available"):
        status = "skipped"
        summary = "Baseline unavailable; anomaly detection skipped cleanly without affecting classification."
    else:
        status = "completed"
        cnt = int(anom.get("anomaly_count") or 0)
        sev = anom.get("severity") or "Normal"
        ver = anom.get("model_version") or "iforest"
        pats = ", ".join(anom.get("patterns") or []) or "none"
        h_txt = f" · History: {hist.get('sample_size', 0)} prior comparable" if hist.get("available") else ""
        summary = f"Model={ver} · {cnt} flagged window(s) · PeakSeverity={sev} · Patterns={pats}{h_txt}"
    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        **state,
        "agent_trace": _append_trace(
            state,
            AgentTraceStep(
                agent="Anomaly Detection Agent",
                status=status,
                duration_ms=ms,
                summary=summary,
                output_schema="AnomalySummary",
            ),
        ),
    }


def _agent_rag_retrieval(state: MultiAgentState) -> MultiAgentState:
    t0 = time.perf_counter()
    guides = state.get("retrieved_guides") or []
    src = state.get("rag_source") or "none_required"
    embed_backend = guides[0].get("embedding_backend") if guides else None
    rag_ctx = RAGContextSummary(
        source=src,
        embedding_backend=embed_backend,
        matched_refs=[
            {"guide_ref": g["guide_ref"], "heading": g["heading"], "similarity": g.get("similarity")}
            for g in guides
        ],
    )
    refs_str = ", ".join(g["guide_ref"] for g in guides) if guides else "none"
    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        **state,
        "rag_context": rag_ctx,
        "agent_trace": _append_trace(
            state,
            AgentTraceStep(
                agent="RAG Retrieval Agent",
                status="completed" if guides else "skipped",
                duration_ms=ms,
                summary=f"Source={src} · Retrieved={refs_str}",
                output_schema="RAGContextSummary",
            ),
        ),
    }


def _agent_root_cause_analysis(state: MultiAgentState) -> MultiAgentState:
    """Single-pass hybrid AI routing (ZERO duplicate LLM calls per provider)."""
    t0 = time.perf_counter()
    route = state.get("effective_route", "disabled")
    source_enum = state.get("source_enum", Source.PRIVATE)
    is_trusted_sample = source_enum is Source.BUILTIN_SAMPLE
    facts_dict = state.get("permitted_facts") or {}
    validated_facts = state.get("validated_facts")

    if route == "disabled" or not state.get("ai_enabled"):
        dual_res = _build_dual_summary(
            validated_facts, [], reason="ai_disabled", fallback_classification=state["classification"]
        )
        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return {
            **state,
            "provider_runs": [],
            "selected_run": None,
            "dual_router": dual_res,
            "agent_trace": _append_trace(
                state,
                AgentTraceStep(
                    agent="Root Cause Analysis Agent",
                    status="skipped",
                    duration_ms=ms,
                    summary="AI disabled; using deterministic rules-only finding.",
                    output_schema="DualRouterResult",
                ),
            ),
        }

    sub_state: HybridWorkflowState = {
        "classification": state["classification"],
        "is_sample": is_trusted_sample,
        "requested_provider": state.get("requested_provider", "ollama"),
        "permitted_facts": facts_dict,
        "evidence_items": state["evidence_items"],
        "retrieved_guides": state["retrieved_guides"],
        "rules_finding": state["rules_finding"],
        "rules_actions": state["rules_actions"],
        "rules_limitations": state["rules_limitations"],
        "ai_enabled": True,
        "ollama_base_url": state["ollama_base_url"],
        "ollama_model": state["ollama_model"],
        "groq_enabled": state["groq_enabled"],
        "groq_api_key": state["groq_api_key"],
        "groq_model": state["groq_model"],
        "timeout_s": state["timeout_s"],
    }

    runs: list[ProviderRunResult] = []
    selected: Optional[ProviderRunResult] = None
    fb_reason = state.get("fallback_reason")
    notice = "private_local_only" if fb_reason == "groq_blocked_for_private_data" else None
    status = "completed"

    if route == "compare":
        with ThreadPoolExecutor(max_workers=2) as pool:
            fg = pool.submit(_execute_single_provider, "groq", sub_state)
            fo = pool.submit(_execute_single_provider, "ollama", sub_state)
            groq_run = fg.result()
            ollama_run = fo.result()
        runs = [groq_run, ollama_run]
        if groq_run.verified:
            selected = groq_run
            if not ollama_run.verified:
                fb_reason = f"ollama_compare_error:{ollama_run.fallback_reason}"
        elif ollama_run.verified:
            selected = ollama_run
            status = "fallback"
            fb_reason = f"groq_compare_fallback_ollama:{groq_run.fallback_reason}"
        else:
            status = "fallback"
            fb_reason = f"compare_failed:groq={groq_run.fallback_reason},ollama={ollama_run.fallback_reason}"
    elif route == "groq":
        g_run = _execute_single_provider("groq", sub_state)
        runs.append(g_run)
        if g_run.verified:
            selected = g_run
        else:
            status = "fallback"
            prior = g_run.fallback_reason or "groq_failed"
            o_run = _execute_single_provider("ollama", sub_state)
            runs.append(o_run)
            if o_run.verified:
                selected = o_run
                fb_reason = f"{prior}->fallback_ollama"
            else:
                fb_reason = f"{prior}->{o_run.fallback_reason or 'ollama_failed'}"
    else:
        o_run = _execute_single_provider("ollama", sub_state)
        runs.append(o_run)
        if o_run.verified:
            selected = o_run
        else:
            status = "fallback"
            fb_reason = o_run.fallback_reason

    dual_res = _build_dual_summary(
        validated_facts,
        runs,
        notice=notice,
        reason=fb_reason if not selected else None,
        fallback_classification=state["classification"],
    )
    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    summary = f"single-pass dual_mode={dual_res.mode} · calls={len(runs)} · verified={sum(1 for r in runs if r.verified)}/{len(runs)}"
    return {
        **state,
        "dual_router": dual_res,
        "provider_runs": runs,
        "selected_run": selected,
        "fallback_reason": fb_reason,
        "agent_trace": _append_trace(
            state,
            AgentTraceStep(
                agent="Root Cause Analysis Agent",
                status=status,
                duration_ms=ms,
                summary=summary,
                output_schema="DualRouterResult + ProviderRunResult[]",
            ),
        ),
    }


def _agent_recommendation(state: MultiAgentState) -> MultiAgentState:
    t0 = time.perf_counter()
    guides = state.get("retrieved_guides") or []
    rules_actions = state.get("rules_actions") or []
    if state["classification"] in ("healthy", "inconclusive"):
        approved: list[RecommendedAction] = []
    elif guides:
        valid_refs = {g["guide_ref"] for g in guides}
        approved = [a for a in rules_actions if a.guide_ref in valid_refs] or rules_actions[:1]
    else:
        approved = []
    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        **state,
        "approved_actions": approved,
        "agent_trace": _append_trace(
            state,
            AgentTraceStep(
                agent="Recommendation Agent",
                status="completed" if approved else "skipped",
                duration_ms=ms,
                summary=f"Approved {len(approved)} versioned runbook action(s).",
                output_schema="RecommendedAction[]",
            ),
        ),
    }


def _agent_evidence_verification(state: MultiAgentState) -> MultiAgentState:
    t0 = time.perf_counter()
    selected = state.get("selected_run")
    valid_ev = {e.ref for e in state.get("evidence_items", [])}
    valid_guides = {g["guide_ref"] for g in state.get("retrieved_guides", [])}

    if selected is not None and selected.verified:
        ev_ok = all(eid in valid_ev for eid in selected.evidence_ids)
        g_ok = all(g in valid_guides for g in selected.guide_refs)
        if not (ev_ok and g_ok):
            selected = None
            state = {**state, "fallback_reason": "verification_gate_rejected_refs"}

    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    if selected is None or not selected.verified:
        runs = state.get("provider_runs") or []
        return {
            **state,
            "mode": "rules_only",
            "final_finding": state["rules_finding"],
            "final_root_cause": None,
            "final_limitations": state["rules_limitations"],
            "final_provider": "disabled",
            "final_model": None,
            "final_latency_ms": runs[-1].latency_ms if runs else None,
            "final_usage": runs[-1].usage if runs else None,
            "agent_trace": _append_trace(
                state,
                AgentTraceStep(
                    agent="Evidence Verification Agent",
                    status="fallback",
                    duration_ms=ms,
                    summary="Retained authoritative rules-only template after verification.",
                    output_schema="AIExplanationDraft (rejected->rules_only)",
                ),
            ),
        }

    merged_lims = list(state["rules_limitations"])
    for lim in selected.limitations:
        if lim.lower() not in {x.lower() for x in merged_lims}:
            merged_lims.append(lim)

    return {
        **state,
        "mode": "assisted",
        "final_finding": selected.finding or state["rules_finding"],
        "final_root_cause": selected.root_cause_explanation,
        "final_limitations": merged_lims[:6],
        "final_provider": selected.provider,
        "final_model": selected.model,
        "final_latency_ms": selected.latency_ms,
        "final_usage": selected.usage,
        "agent_trace": _append_trace(
            state,
            AgentTraceStep(
                agent="Evidence Verification Agent",
                status="completed",
                duration_ms=ms,
                summary=f"Verified {selected.provider}:{selected.model} citing {selected.evidence_ids}.",
                output_schema="AIExplanationDraft (verified)",
            ),
        ),
    }


def _agent_report_generation(state: MultiAgentState) -> MultiAgentState:
    t0 = time.perf_counter()
    ms = round((time.perf_counter() - t0) * 1000.0, 2)
    step = AgentTraceStep(
        agent="Report Generation Agent",
        status="completed",
        duration_ms=ms,
        summary=f"Assembled VerifiedReport ({state.get('mode')}) with {len(state.get('agent_trace', [])) + 1} agent steps.",
        output_schema="VerifiedReport",
    )
    return {
        **state,
        "agent_trace": _append_trace(state, step),
    }


def _build_multi_agent_graph():
    from langgraph.graph import END, StateGraph  # type: ignore

    g = StateGraph(MultiAgentState)
    g.add_node("incident_investigation", _agent_incident_investigation)
    g.add_node("log_analysis", _agent_log_analysis)
    g.add_node("network_analysis", _agent_network_analysis)
    g.add_node("anomaly_detection", _agent_anomaly_detection)
    g.add_node("rag_retrieval", _agent_rag_retrieval)
    g.add_node("root_cause_analysis", _agent_root_cause_analysis)
    g.add_node("recommendation", _agent_recommendation)
    g.add_node("evidence_verification", _agent_evidence_verification)
    g.add_node("report_generation", _agent_report_generation)

    g.set_entry_point("incident_investigation")
    g.add_edge("incident_investigation", "log_analysis")
    g.add_edge("log_analysis", "network_analysis")
    g.add_edge("network_analysis", "anomaly_detection")
    g.add_edge("anomaly_detection", "rag_retrieval")
    g.add_edge("rag_retrieval", "root_cause_analysis")
    g.add_edge("root_cause_analysis", "recommendation")
    g.add_edge("recommendation", "evidence_verification")
    g.add_edge("evidence_verification", "report_generation")
    g.add_edge("report_generation", END)
    return g.compile()


def run_multi_agent_workflow(
    *,
    case_id: str,
    service: str,
    classification: str,
    is_sample: bool,
    verified_builtin_sample: bool,
    requested_provider: str,
    permitted_facts: dict[str, Any],
    evidence_items: list[EvidenceItem],
    retrieved_guides: list[dict],
    rag_source: str,
    rules_finding: str,
    rules_actions: list[RecommendedAction],
    rules_limitations: list[str],
    input_quality_dict: dict[str, Any],
    ai_enabled: bool,
    budget_seconds: float = 20.0,
    anomaly_summary_dict: Optional[dict[str, Any]] = None,
    historical_comparison_dict: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Run all 9 LangGraph agents (Phase 3 core 8 + Phase 4 Anomaly Detection) in a single pass per provider."""
    from app.config import get_settings

    settings = get_settings()
    initial: MultiAgentState = {
        "case_id": case_id,
        "service": service,
        "classification": classification,
        "is_sample": is_sample,
        "verified_builtin_sample": verified_builtin_sample,
        "requested_provider": requested_provider or settings.ai_provider or "ollama",
        "permitted_facts": permitted_facts,
        "evidence_items": evidence_items,
        "retrieved_guides": retrieved_guides,
        "rag_source": rag_source,
        "rules_finding": rules_finding,
        "rules_actions": rules_actions,
        "rules_limitations": rules_limitations,
        "input_quality_dict": input_quality_dict,
        "anomaly_summary_dict": anomaly_summary_dict,
        "historical_comparison_dict": historical_comparison_dict,
        "ai_enabled": ai_enabled,
        "ollama_base_url": settings.ollama_base_url,
        "ollama_model": settings.ollama_model,
        "groq_enabled": settings.groq_enabled,
        "groq_api_key": settings.groq_api_key,
        "groq_model": settings.groq_model,
        "timeout_s": float(settings.ai_timeout_seconds),
        "budget_seconds": budget_seconds,
        "agent_trace": [],
    }

    try:
        compiled = _build_multi_agent_graph()
        out = compiled.invoke(initial)
    except Exception as exc:
        logger.warning("LangGraph multi-agent fallback (%s).", type(exc).__name__)
        s = _agent_incident_investigation(initial)
        s = _agent_log_analysis(s)
        s = _agent_network_analysis(s)
        s = _agent_anomaly_detection(s)
        s = _agent_rag_retrieval(s)
        s = _agent_root_cause_analysis(s)
        s = _agent_recommendation(s)
        s = _agent_evidence_verification(s)
        out = _agent_report_generation(s)

    return {
        "mode": out.get("mode", "rules_only"),
        "requested_provider": initial["requested_provider"],
        "fallback_reason": out.get("fallback_reason"),
        "finding": out.get("final_finding", rules_finding),
        "root_cause_explanation": out.get("final_root_cause"),
        "actions": out.get("approved_actions", rules_actions),
        "limitations": out.get("final_limitations", rules_limitations),
        "prompt_version": PROMPT_VERSION,
        "ai_provider": out.get("final_provider", "disabled"),
        "ai_model": out.get("final_model"),
        "ai_latency_ms": out.get("final_latency_ms"),
        "ai_usage": out.get("final_usage"),
        "ai_runs": out.get("provider_runs", []),
        "dual_router": out.get("dual_router"),
        "agent_trace": out.get("agent_trace", []),
        "rag_context": out.get("rag_context"),
    }
