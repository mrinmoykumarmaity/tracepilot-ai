"""Deterministic 8-class incident classifier, evidence builder, and clock-aligned packet matcher."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from statistics import median
from typing import Optional

from .constants import (
    CLASS_ACTION_CODES,
    CLASS_LABELS,
    CLASS_TO_RUNBOOK_ID,
    FAILURE_CLASSES,
    LIMITS,
    MISSING_EVIDENCE_BY_CLASS,
    RUNBOOK_ACTIVE_VERSION,
)
from .parser_log import ParsedLogResult
from .parser_pcap import ParsedPcapResult, PcapObservation
from .schemas import (
    CompetingSignal,
    EvidenceItem,
    MinuteBucketCount,
    RecommendedAction,
    RedactedAttempt,
)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _match_packet_context(
    attempts: list[RedactedAttempt],
    pcap: Optional[ParsedPcapResult],
) -> tuple[Optional[EvidenceItem], Optional[bool], list[str], Optional[RedactedAttempt]]:
    """Match unambiguous packet metadata within 2 seconds when clocks align."""
    notes: list[str] = []
    if not pcap or not pcap.observations:
        return None, None, notes, None

    window_s = LIMITS["PCAP_MATCH_WINDOW_SECONDS"]
    handshakes = [o for o in pcap.observations if o.event_hint in ("tcp_syn", "tcp_syn_ack", "tcp_rst", "dns_nxdomain")]
    if not handshakes:
        notes.append("PCAP contained no TCP handshake, reset, or DNS NXDOMAIN events to correlate.")
        return None, False, notes, None

    failure_attempts = [a for a in attempts if a.is_failure]
    target_attempts = failure_attempts if failure_attempts else attempts

    candidate_matches: list[tuple[RedactedAttempt, PcapObservation, float]] = []
    for obs in handshakes:
        close = []
        for att in target_attempts:
            delta = (att.ts - obs.ts).total_seconds()
            if -window_s <= delta <= window_s:
                close.append((att, abs(delta)))
        if len(close) == 1:
            candidate_matches.append((close[0][0], obs, close[0][1]))
        elif len(close) > 1:
            close.sort(key=lambda item: item[1])
            if close[0][1] < close[1][1] and close[0][1] <= 1.0:
                candidate_matches.append((close[0][0], obs, close[0][1]))

    if not candidate_matches:
        notes.append("No unambiguous packet observation matched within 2 seconds of application attempts; clocks may be misaligned or match was ambiguous.")
        return None, False, notes, None

    syn_matches = [m for m in candidate_matches if m[1].event_hint == "tcp_syn"]
    chosen_att, chosen_obs, delta_s = sorted(
        syn_matches if syn_matches else candidate_matches,
        key=lambda item: (0 if item[0].retry_after_s is not None else 1, item[2], item[1].packet_number),
    )[0]

    ts_iso = _ensure_utc(chosen_obs.ts).strftime("%Y-%m-%dT%H:%M:%SZ")
    event_desc = {
        "tcp_syn": "a TCP handshake (SYN)",
        "tcp_syn_ack": "a TCP handshake response (SYN-ACK)",
        "tcp_rst": "a TCP reset (RST)",
        "dns_nxdomain": "a DNS NXDOMAIN response",
    }.get(chosen_obs.event_hint or "", "a network event")

    item = EvidenceItem(
        ref="E03",
        kind="pcap_context",
        title="Packet Metadata Context (Approximate Match)",
        summary=(
            f"The capture shows {event_desc} at {ts_iso} UTC (packet #{chosen_obs.packet_number}, "
            f"within {delta_s:.1f}s of attempt {chosen_att.attempt_id}). "
            "This supports a connection attempt. It cannot establish an encrypted HTTP status."
        ),
        locator={
            "packet_number": chosen_obs.packet_number,
            "matched_attempt_id": chosen_att.attempt_id,
            "matched_line_number": chosen_att.line_number,
            "clock_delta_s": round(delta_s, 3),
            "approximate": True,
        },
        event_ts=ts_iso,
        safe_facts={
            "protocol": chosen_obs.protocol,
            "event_hint": chosen_obs.event_hint,
            "tcp_flags": chosen_obs.tcp_flags,
            "dst_port": chosen_obs.dst_port,
            "src_alias": chosen_obs.src_alias,
            "dst_alias": chosen_obs.dst_alias,
            "encrypted_status_inferred": False,
        },
        upload_kind="pcap",
    )
    notes.append(f"PCAP observation packet #{chosen_obs.packet_number} matched approximately within {delta_s:.1f}s of {chosen_att.attempt_id}.")
    return item, True, notes, chosen_att


def build_timeline(attempts: list[RedactedAttempt], window_start: datetime, window_end: datetime) -> list[MinuteBucketCount]:
    """Compute per-minute UTC attempt counts covering [window_start, window_end)."""
    ws = _ensure_utc(window_start).replace(second=0, microsecond=0)
    we = _ensure_utc(window_end)

    by_minute: dict[str, list[RedactedAttempt]] = defaultdict(list)
    for att in attempts:
        by_minute[att.minute_bucket].append(att)

    buckets: list[MinuteBucketCount] = []
    cur = ws
    # Generate continuous minute buckets up to max 1440 minutes (24h) to avoid huge empty arrays
    steps = 0
    while cur < we and steps < 1440:
        key = cur.strftime("%Y-%m-%dT%H:%M:00Z")
        label = cur.strftime("%H:%M")
        rows = by_minute.get(key, [])
        total = len(rows)
        fails = sum(1 for r in rows if r.is_failure)
        succ = total - fails
        class_counts: dict[str, int] = dict(
            Counter(r.classification for r in rows if r.is_failure and r.classification)
        )
        dominant = max(class_counts, key=class_counts.get) if class_counts else None
        latencies = [r.latency_ms for r in rows if r.latency_ms is not None]
        med_lat = round(float(median(latencies)), 2) if latencies else None

        buckets.append(
            MinuteBucketCount(
                minute=key,
                label=label,
                attempts=total,
                failures=fails,
                successes=succ,
                failure_rate_pct=round((fails / total) * 100.0, 2) if total > 0 else 0.0,
                dominant_signal=dominant,
                counts_by_class=class_counts,
                median_latency_ms=med_lat,
            )
        )
        from datetime import timedelta

        cur += timedelta(minutes=1)
        steps += 1

    # Ensure any bucket present in attempts (if window > 24h) is included
    existing_keys = {b.minute for b in buckets}
    for key in sorted(by_minute.keys()):
        if key not in existing_keys:
            rows = by_minute[key]
            total = len(rows)
            fails = sum(1 for r in rows if r.is_failure)
            succ = total - fails
            class_counts = dict(Counter(r.classification for r in rows if r.is_failure and r.classification))
            dominant = max(class_counts, key=class_counts.get) if class_counts else None
            latencies = [r.latency_ms for r in rows if r.latency_ms is not None]
            buckets.append(
                MinuteBucketCount(
                    minute=key,
                    label=key[11:16],
                    attempts=total,
                    failures=fails,
                    successes=succ,
                    failure_rate_pct=round((fails / total) * 100.0, 2) if total > 0 else 0.0,
                    dominant_signal=dominant,
                    counts_by_class=class_counts,
                    median_latency_ms=round(float(median(latencies)), 2) if latencies else None,
                )
            )
    return buckets


def _default_rules_action(classification: str) -> Optional[RecommendedAction]:
    """Build baseline approved runbook action reference if class is one of the 8 known classes."""
    runbook_id = CLASS_TO_RUNBOOK_ID.get(classification)
    if not runbook_id:
        return None
    action_templates = {
        "rate_limit": (
            "Check provider quota and request rate",
            "Check the provider's quota and client request rate. Respect any Retry-After delay before issuing a safe retry.",
            "2",
        ),
        "auth_rejected": (
            "Verify credential selection and expiry",
            "Confirm which credential or token the client selected, check expiration, and verify scoped permissions. Never display raw secrets.",
            "2",
        ),
        "upstream_503": (
            "Check dependency status and service logs",
            "Check the named upstream dependency's status page or corresponding service log to confirm availability and maintenance windows.",
            "2",
        ),
        "request_timeout": (
            "Compare elapsed duration against client deadline",
            "Compare observed request latency against the configured client timeout deadline and inspect downstream processing bottlenecks.",
            "2",
        ),
        "dns_name_error": (
            "Confirm hostname and DNS resolver response",
            "Verify the configured service hostname for typos and inspect DNS resolver responses and TTL configuration.",
            "2",
        ),
        "tcp_refused": (
            "Confirm target address, port, and listener",
            "Verify the configured host and port, confirm the target process is listening, and check local firewall rules.",
            "2",
        ),
        "tls_cert_error": (
            "Check certificate chain, hostname, and clock",
            "Inspect the server certificate validity dates, SAN/hostname match, trust chain, and client system clock alignment.",
            "2",
        ),
        "db_pool_timeout": (
            "Inspect database pool usage and slow queries",
            "Compare active connection pool usage with wait times, max pool size, and long-running queries holding connections.",
            "2",
        ),
    }
    title, summary, section = action_templates[classification]
    return RecommendedAction(
        code=CLASS_ACTION_CODES[classification],
        title=title,
        summary=summary,
        source=runbook_id,
        guide_ref=f"{runbook_id}:{RUNBOOK_ACTIVE_VERSION}:s{section}",
        version=RUNBOOK_ACTIVE_VERSION,
        section=section,
    )


def classify_incident(
    parsed_log: ParsedLogResult,
    window_start: datetime,
    window_end: datetime,
    pcap: Optional[ParsedPcapResult] = None,
) -> dict:
    """Apply deterministic classification rules and build stable evidence items E01..En."""
    attempts = parsed_log.attempts
    total_attempts = len(attempts)
    failed_attempts = [a for a in attempts if a.is_failure]
    failures = len(failed_attempts)
    successes = total_attempts - failures
    failure_rate_pct = round((failures / total_attempts) * 100.0, 2) if total_attempts > 0 else 0.0

    # Count every failure (including unknown / unclassified) in denominator
    class_counter = Counter(a.classification or "unclassified" for a in failed_attempts)
    competing_signals: list[CompetingSignal] = []
    for cls_name, count in class_counter.most_common():
        competing_signals.append(
            CompetingSignal(
                classification=cls_name,
                label=CLASS_LABELS.get(cls_name, f"Unclassified ({cls_name})"),
                count=count,
                share_pct=round((count / failures) * 100.0, 2) if failures > 0 else 0.0,
            )
        )

    timeline = build_timeline(attempts, window_start, window_end)
    first_affected = next((b.label for b in timeline if b.failures > 0), None)
    first_affected_full = next((b.minute for b in timeline if b.failures > 0), None)

    min_failures = LIMITS["CLASSIFIER_MIN_FAILURES"]
    dominance_threshold = LIMITS["CLASSIFIER_DOMINANCE_THRESHOLD"]
    missing_evidence_request: Optional[str] = None

    if failures == 0:
        classification = "healthy"
    else:
        recognized = [(c, cnt) for c, cnt in class_counter.most_common() if c in FAILURE_CLASSES]
        if recognized:
            top_class, top_count = recognized[0]
            share = top_count / failures
        else:
            top_class, top_count, share = "unclassified", 0, 0.0

        if failures >= min_failures and top_class in FAILURE_CLASSES and share >= dominance_threshold:
            classification = top_class
        else:
            classification = "inconclusive"
            # Ask for the most useful missing record grounded in competing classes
            if recognized:
                lead_cls = recognized[0][0]
                missing_evidence_request = f"Please provide the {MISSING_EVIDENCE_BY_CLASS.get(lead_cls, MISSING_EVIDENCE_BY_CLASS['default'])}."
            else:
                missing_evidence_request = f"Please provide the {MISSING_EVIDENCE_BY_CLASS['default']}."

    # Build stable evidence items
    evidence: list[EvidenceItem] = []

    # E01: Aggregate summary
    if classification == "healthy":
        e01_summary = f"Of {total_attempts} unique attempts in the window, 0 failed and {successes} succeeded."
    elif classification == "inconclusive":
        parts = ", ".join(f"{s.count} {s.classification}" for s in competing_signals[:4])
        e01_summary = (
            f"Of {total_attempts} unique attempts in the window, {failures} failed ({failure_rate_pct:.0f}%). "
            f"Competing signals: {parts}. No single recognized class reached the 70% threshold."
        )
    else:
        top_count = class_counter[classification]
        first_txt = f" The first affected minute began at {first_affected} UTC." if first_affected else ""
        e01_summary = (
            f"Of {total_attempts} unique attempts in the window, {top_count} returned {classification} signals "
            f"({failures} total failures, {successes} successes).{first_txt}"
        )

    evidence.append(
        EvidenceItem(
            ref="E01",
            kind="aggregate",
            title="Incident Aggregate Summary",
            summary=e01_summary,
            locator={
                "line_start": min(a.line_number for a in attempts),
                "line_end": max(a.line_number for a in attempts),
                "window_start": _ensure_utc(window_start).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "window_end": _ensure_utc(window_end).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
            event_ts=first_affected_full,
            safe_facts={
                "attempts": total_attempts,
                "failures": failures,
                "successes": successes,
                "failure_rate_pct": failure_rate_pct,
                "first_affected_minute": first_affected,
                "counts_by_class": dict(class_counter),
            },
            upload_kind="log",
        )
    )

    # Match optional PCAP first so E02 can highlight the correlated failing attempt when present
    pcap_ev, clock_aligned, pcap_notes, pcap_matched_att = _match_packet_context(attempts, pcap)

    # E02: Representative redacted source row (prefer PCAP-correlated row of winning class, else retry_after_s row)
    representative: Optional[RedactedAttempt] = None
    if classification in FAILURE_CLASSES:
        cls_rows = [a for a in failed_attempts if a.classification == classification]
        if pcap_matched_att is not None and pcap_matched_att.classification == classification:
            representative = pcap_matched_att
        else:
            with_retry = [a for a in cls_rows if a.retry_after_s is not None]
            representative = with_retry[0] if with_retry else cls_rows[0]
    elif failed_attempts:
        representative = failed_attempts[0]
    elif attempts:
        representative = attempts[0]

    if representative is not None:
        rep_ts = _ensure_utc(representative.ts).strftime("%Y-%m-%dT%H:%M:%SZ")
        detail_parts = [f"Attempt {representative.attempt_id}"]
        if representative.status is not None:
            detail_parts.append(f"recorded HTTP {representative.status}")
        if representative.error_code:
            detail_parts.append(f"recorded error_code {representative.error_code}")
        if representative.retry_after_s is not None:
            detail_parts.append(f"with a Retry-After value of {representative.retry_after_s} seconds")
        if representative.latency_ms is not None:
            detail_parts.append(f"(latency {representative.latency_ms:.0f} ms)")
        e02_summary = " ".join(detail_parts) + "."
        if representative.retry_after_s is not None:
            e02_summary += " That delay applies to this response."

        evidence.append(
            EvidenceItem(
                ref="E02",
                kind="log_line",
                title=f"Redacted Log Line {representative.line_number}",
                summary=e02_summary,
                locator={
                    "line_number": representative.line_number,
                    "attempt_id": representative.attempt_id,
                },
                event_ts=rep_ts,
                safe_facts={
                    "line_number": representative.line_number,
                    "ts": rep_ts,
                    "service": representative.service,
                    "attempt_id": representative.attempt_id,
                    "status": representative.status,
                    "error_code": representative.error_code,
                    "latency_ms": representative.latency_ms,
                    "retry_after_s": representative.retry_after_s,
                    "peer_alias": representative.peer_alias,
                    "dependency": representative.dependency,
                    "classification": representative.classification,
                },
                upload_kind="log",
            )
        )

    # E03: Optional PCAP metadata context
    if pcap_ev is not None:
        evidence.append(pcap_ev)

    # Add concise limitations
    limitations: list[str] = [
        "Counts represent unique request attempts (including retries), not unique users.",
    ]
    if classification == "rate_limit":
        limitations.append("The exact quota limit and which quota bucket was exceeded are unknown from the application log.")
    elif classification == "auth_rejected":
        limitations.append("Credentials, tokens, and authorization headers are redacted and excluded from storage.")
    elif classification == "inconclusive":
        limitations.append("No single recognized failure class covered at least 70% of failures (minimum 3 failures required).")
    if pcap is not None:
        limitations.append("Packet metadata cannot establish an encrypted HTTP status code.")
    if parsed_log.quality.conflicting_duplicate_rows > 0:
        limitations.append(f"{parsed_log.quality.conflicting_duplicate_rows} conflicting duplicate row(s) were excluded from counts.")

    # Deterministic finding text
    if classification == "healthy":
        finding = f"All {total_attempts} unique attempts in the UTC window succeeded with zero failures."
    elif classification == "inconclusive":
        parts = ", ".join(f"{s.count} {s.classification}" for s in competing_signals[:4])
        finding = (
            f"Classification is inconclusive across {failures} failed attempts ({parts}). "
            f"{missing_evidence_request or 'Additional dependency logs are required.'}"
        )
    elif classification == "rate_limit":
        finding = (
            f"The service returned HTTP 429 on {class_counter['rate_limit']} of {total_attempts} unique attempts "
            f"({failure_rate_pct:.0f}% failure rate), consistent with rate limiting."
        )
    else:
        lbl = CLASS_LABELS.get(classification, classification)
        finding = (
            f"The dominant observed failure signal is {lbl} ({class_counter[classification]} of {failures} failed attempts, "
            f"{total_attempts} total attempts)."
        )

    # Default action (for rules-only mode)
    default_action = _default_rules_action(classification)
    actions = [default_action] if default_action is not None else []
    if classification == "rate_limit" and representative and representative.retry_after_s is not None and actions:
        actions[0].summary = (
            f"Check the provider's quota and client request rate. For a safe retry of {representative.attempt_id}, "
            f"respect the {representative.retry_after_s}-second Retry-After delay."
        )

    # Attach PCAP notes to quality summary
    quality = parsed_log.quality.model_copy(deep=True)
    if pcap is not None:
        quality.pcap_attached = True
        quality.pcap_packets_inspected = pcap.packets_inspected
        quality.pcap_packets_retained = pcap.packets_retained
        quality.pcap_clock_aligned = clock_aligned
        quality.notes.extend(pcap.notes)
        quality.notes.extend(pcap_notes)

    return {
        "classification": classification,
        "classification_label": CLASS_LABELS.get(classification, classification),
        "attempts": total_attempts,
        "failures": failures,
        "successes": successes,
        "failure_rate_pct": failure_rate_pct,
        "first_affected_minute": first_affected,
        "finding": finding,
        "competing_signals": competing_signals,
        "missing_evidence_request": missing_evidence_request,
        "evidence": evidence,
        "timeline": timeline,
        "actions": actions,
        "limitations": limitations,
        "input_quality": quality,
        "representative_attempt": representative,
    }
