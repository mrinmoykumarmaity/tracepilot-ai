"""ReportLab PDF exporter rendering strictly from the stored VerifiedReport snapshot."""

from __future__ import annotations

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .schemas import VerifiedReport

# Brand palette matching TracePilot UI
NAVY = colors.HexColor("#0F172A")
COBALT = colors.HexColor("#1D4ED8")
SLATE = colors.HexColor("#475569")
LIGHT_BG = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#CBD5E1")
TEAL = colors.HexColor("#0F766E")
AMBER = colors.HexColor("#B45309")
WHITE = colors.white


def _esc(text: object) -> str:
    """Escape XML special characters for ReportLab Paragraph markup."""
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def render_report_pdf(report: VerifiedReport) -> bytes:
    """Generate a PDF document matching the stored VerifiedReport snapshot."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"TracePilot Report - {report.case_id}",
        author="TracePilot",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "TPTitle",
        parent=styles["Heading1"],
        fontSize=20,
        leading=24,
        textColor=NAVY,
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "TPSubtitle",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        textColor=SLATE,
        spaceAfter=10,
    )
    h2_style = ParagraphStyle(
        "TPH2",
        parent=styles["Heading2"],
        fontSize=12.5,
        leading=16,
        textColor=COBALT,
        spaceBefore=12,
        spaceAfter=5,
    )
    body_style = ParagraphStyle(
        "TPBody",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13.5,
        textColor=NAVY,
        spaceAfter=4,
    )
    mono_style = ParagraphStyle(
        "TPMono",
        parent=styles["Normal"],
        fontName="Courier",
        fontSize=8.5,
        leading=11.5,
        textColor=NAVY,
    )
    badge_style = ParagraphStyle(
        "TPBadge",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11,
        textColor=AMBER if report.is_sample or report.mode == "rules_only" else TEAL,
    )

    story = []

    # Header
    mode_text = "RULES-ONLY MODE" if report.mode == "rules_only" else "AI-ASSISTED MODE"
    sample_text = " | SYNTHETIC SAMPLE" if report.is_sample else " | PRIVATE CASE"
    story.append(Paragraph(f"TracePilot Incident Report: {_esc(report.case_id)}", title_style))
    story.append(Paragraph(f"<b>{_esc(mode_text + sample_text)}</b>", badge_style))
    story.append(
        Paragraph(
            f"Service: <b>{_esc(report.service)}</b> &nbsp;|&nbsp; "
            f"Window (UTC, end exclusive): {_esc(report.window_start)} to {_esc(report.window_end)} &nbsp;|&nbsp; "
            f"Generated: {_esc(report.created_at)}",
            subtitle_style,
        )
    )

    # KPI Summary Table
    kpi_data = [
        ["Classification", "Attempts", "Failures", "Successes", "Failure Rate"],
        [
            report.classification,
            str(report.attempts),
            str(report.failures),
            str(report.successes),
            f"{report.failure_rate_pct:.1f}%",
        ],
    ]
    kpi_table = Table(kpi_data, colWidths=[56 * mm, 28 * mm, 28 * mm, 28 * mm, 32 * mm])
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), WHITE),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("BACKGROUND", (0, 1), (-1, 1), LIGHT_BG),
                ("TEXTCOLOR", (0, 1), (-1, 1), NAVY),
                ("FONTNAME", (0, 1), (-1, 1), "Courier-Bold"),
                ("FONTSIZE", (0, 1), (-1, 1), 10.5),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
            ]
        )
    )
    story.append(kpi_table)
    story.append(Spacer(1, 6))
    story.append(Paragraph("<i>Note: Counts represent unique request attempts (including retries), not unique users.</i>", subtitle_style))

    # Finding
    story.append(Paragraph("Primary Finding", h2_style))
    story.append(Paragraph(f"<b>{_esc(report.classification_label)}</b>", body_style))
    story.append(Paragraph(_esc(report.finding), body_style))
    if report.root_cause_explanation:
        story.append(Paragraph(f"<b>Root cause explanation:</b> {_esc(report.root_cause_explanation)}", body_style))
    if report.missing_evidence_request:
        story.append(Paragraph(f"<b>Requested missing evidence:</b> {_esc(report.missing_evidence_request)}", body_style))
    if report.fallback_reason:
        story.append(Paragraph(f"<i>Fallback reason: {_esc(report.fallback_reason)}</i>", subtitle_style))

    # Competing signals
    if report.competing_signals:
        story.append(Paragraph("Signal Breakdown", h2_style))
        sig_rows = [["Classification", "Count", "Share of Failures"]]
        for sig in report.competing_signals:
            sig_rows.append([sig.classification, str(sig.count), f"{sig.share_pct:.1f}%"])
        sig_table = Table(sig_rows, colWidths=[96 * mm, 36 * mm, 40 * mm])
        sig_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                    ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(sig_table)

    # Timeline Table
    story.append(Paragraph("Per-Minute Timeline (UTC)", h2_style))
    tl_rows = [["Minute (UTC)", "Attempts", "Failures", "Successes", "Failure Rate"]]
    for b in report.timeline[:60]:
        tl_rows.append([b.label, str(b.attempts), str(b.failures), str(b.successes), f"{b.failure_rate_pct:.1f}%"])
    tl_table = Table(tl_rows, colWidths=[44 * mm, 32 * mm, 32 * mm, 32 * mm, 32 * mm])
    tl_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, 1), (-1, -1), "Courier"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(tl_table)

    # Evidence
    story.append(Paragraph("Supporting Evidence", h2_style))
    ev_rows = [["Ref", "Source", "Summary"]]
    for ev in report.evidence:
        ev_rows.append([
            Paragraph(f"<b>{_esc(ev.ref)}</b>", mono_style),
            Paragraph(_esc(ev.kind.replace("_", " ").upper()), body_style),
            Paragraph(_esc(ev.summary), body_style),
        ])
    ev_table = Table(ev_rows, colWidths=[18 * mm, 30 * mm, 124 * mm], repeatRows=1)
    ev_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(ev_table)

    # Recommended Actions
    story.append(Paragraph("Recommended Next Steps", h2_style))
    if report.actions:
        for act in report.actions:
            story.append(
                Paragraph(
                    f"<b>{_esc(act.title)}</b> ({_esc(act.source)} / {_esc(act.version)} section {_esc(act.section)} / {_esc(act.guide_ref)})<br/>"
                    f"{_esc(act.summary)}",
                    body_style,
                )
            )
    else:
        story.append(
            Paragraph(
                "No runbook action was attached because the diagnosis requires additional evidence or no matching approved section qualified.",
                body_style,
            )
        )

    # AI Model Comparison Metrics (when one or more AI provider runs occurred)
    if report.ai_runs:
        story.append(Paragraph("AI Model Comparison &amp; Verification Metrics", h2_style))
        m_rows = [["Provider", "Model", "Verified", "Latency", "Tokens", "Cited Refs"]]
        for r in report.ai_runs:
            lat = f"{r.latency_ms:.0f} ms" if r.latency_ms is not None else "—"
            tok = (
                f"{r.usage.total_tokens} ({r.usage.prompt_tokens or 0}/{r.usage.completion_tokens or 0})"
                if r.usage and r.usage.total_tokens is not None
                else "—"
            )
            refs = ", ".join(list(r.evidence_ids) + list(r.guide_refs)) or (r.fallback_reason or "—")
            m_rows.append([
                r.provider.upper(),
                _esc(r.model or "n/a"),
                "Yes" if r.verified else "Fallback",
                lat,
                tok,
                _esc(refs[:48]),
            ])
        m_table = Table(m_rows, colWidths=[20 * mm, 36 * mm, 18 * mm, 22 * mm, 30 * mm, 46 * mm])
        m_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTNAME", (0, 1), (-1, -1), "Courier"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(m_table)

    # Multi-Agent Pipeline Trace (when present)
    if report.agent_trace:
        story.append(Paragraph("LangGraph Agent Workflow Trace", h2_style))
        a_rows = [["Agent", "Status", "Duration", "Summary"]]
        for step in report.agent_trace:
            a_rows.append([
                _esc(step.agent),
                step.status,
                f"{step.duration_ms:.1f} ms",
                _esc(step.summary[:80]),
            ])
        a_table = Table(a_rows, colWidths=[48 * mm, 20 * mm, 20 * mm, 84 * mm])
        a_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(a_table)

    # Phase 4: ML Anomaly Detection Summary, Severity & Vector Timeline Chart
    anom = report.anomaly_summary
    story.append(Paragraph("ML Anomaly Detection &amp; Statistical Analysis", h2_style))
    sev_txt = anom.severity if anom.severity else ("Normal" if anom.available else "Baseline unavailable")
    score_txt = f"{anom.max_anomaly_score:.4f}" if anom.max_anomaly_score is not None else "—"
    mean_txt = f"{anom.mean_anomaly_score:.4f}" if anom.mean_anomaly_score is not None else "—"
    anom_rows = [
        ["Status", "Peak Severity", "Flagged Windows", "Model Version", "Min / Mean Score"],
        [
            _esc(anom.status),
            _esc(sev_txt),
            str(anom.anomaly_count or len(anom.flagged_minutes)),
            _esc(anom.model_version or "none"),
            f"{score_txt} / {mean_txt}",
        ],
    ]
    anom_table = Table(anom_rows, colWidths=[46 * mm, 26 * mm, 26 * mm, 36 * mm, 38 * mm])
    anom_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(anom_table)
    if anom.explanation:
        story.append(Paragraph(_esc(anom.explanation), body_style))
    if anom.patterns:
        story.append(Paragraph(f"<b>Detected Patterns:</b> {_esc(', '.join(p.replace('_', ' ') for p in anom.patterns))}", body_style))
    if anom.recommendations:
        story.append(Paragraph("<b>Anomaly Troubleshooting Recommendations:</b>", body_style))
        for rec in anom.recommendations[:4]:
            story.append(Paragraph(f"&bull; {_esc(rec)}", body_style))

    # Vector Anomaly Timeline Chart (failure % per minute, anomalous minutes in crimson)
    if report.timeline:
        from reportlab.graphics.shapes import Drawing, Line, Rect, String
        bars = report.timeline[:20]
        w_pt, h_pt = 480, 92
        drawing = Drawing(w_pt, h_pt)
        drawing.add(Rect(0, 0, w_pt, h_pt, fillColor=colors.HexColor("#F8FAFC"), strokeColor=BORDER, strokeWidth=0.5))
        left_pad, bottom_pad, top_pad, right_pad = 30, 18, 12, 12
        plot_w = w_pt - left_pad - right_pad
        plot_h = h_pt - bottom_pad - top_pad
        drawing.add(Line(left_pad, bottom_pad, left_pad + plot_w, bottom_pad, strokeColor=colors.HexColor("#94A3B8"), strokeWidth=0.6))
        label_color = colors.HexColor("#64748B")
        drawing.add(String(4, bottom_pad + plot_h - 4, "100%", fontName="Helvetica", fontSize=6, fillColor=label_color))
        drawing.add(String(12, bottom_pad, "0%", fontName="Helvetica", fontSize=6, fillColor=label_color))
        step = plot_w / max(1, len(bars))
        bar_w = max(6, step * 0.62)
        for i, b in enumerate(bars):
            frac = max(0.0, min(1.0, float(b.failure_rate_pct) / 100.0))
            bh = max(1.5, frac * plot_h) if b.attempts > 0 else 0
            bx = left_pad + i * step + (step - bar_w) / 2
            fill = colors.HexColor("#DC2626") if b.anomaly_flag else colors.HexColor("#2563EB")
            if bh > 0:
                drawing.add(Rect(bx, bottom_pad, bar_w, bh, fillColor=fill, strokeColor=None))
            if i % max(1, len(bars) // 10) == 0:
                drawing.add(String(bx, 5, b.label, fontName="Helvetica", fontSize=5.5, fillColor=label_color))
        story.append(Spacer(1, 4))
        story.append(Paragraph("<i>Anomaly Timeline (blue = normal minute, red = flagged anomaly, height = failure rate %)</i>", subtitle_style))
        story.append(drawing)

    # Historical Incident Comparison (when prior comparable cases exist)
    hist = report.historical_comparison
    if hist and hist.available:
        story.append(Paragraph("Historical Incident Comparison", h2_style))
        story.append(Paragraph(_esc(hist.summary), body_style))

    # Input Quality & Limitations
    story.append(Paragraph("Input Quality &amp; Limitations", h2_style))
    iq = report.input_quality
    story.append(
        Paragraph(
            f"Lines read: {iq.total_lines} &nbsp;|&nbsp; Accepted: {iq.accepted_rows} &nbsp;|&nbsp; "
            f"Skipped: {iq.skipped_lines} &nbsp;|&nbsp; Duplicates: {iq.duplicate_rows} &nbsp;|&nbsp; "
            f"Conflicting duplicates: {iq.conflicting_duplicate_rows} &nbsp;|&nbsp; "
            f"PCAP attached: {'Yes' if iq.pcap_attached else 'No'}",
            body_style,
        )
    )
    for lim in report.limitations:
        story.append(Paragraph(f"&bull; {_esc(lim)}", body_style))

    # Version & AI metrics footer
    story.append(Spacer(1, 8))
    v = report.versions
    metrics_bits = []
    if report.ai_latency_ms is not None:
        metrics_bits.append(f"Latency: {report.ai_latency_ms:.0f} ms")
    if report.ai_usage and report.ai_usage.total_tokens is not None:
        metrics_bits.append(f"Tokens: {report.ai_usage.total_tokens} (in {report.ai_usage.prompt_tokens or 0} / out {report.ai_usage.completion_tokens or 0})")
    metrics_txt = (" | " + " | ".join(metrics_bits)) if metrics_bits else ""
    story.append(
        Paragraph(
            f"Versions — Rules: {_esc(v.rules_version)} | Runbooks: {_esc(v.runbook_version)} | "
            f"Index: {_esc(v.index_version)} | Prompt: {_esc(v.prompt_version)} | "
            f"AI Provider: {_esc(v.ai_provider)}"
            + (f" ({_esc(v.ai_model)})" if v.ai_model else "")
            + _esc(metrics_txt),
            subtitle_style,
        )
    )

    doc.build(story)
    return buf.getvalue()
