"""AI security & prompt-injection defense helpers for LangGraph and incident chatbot prompts.

Separates trusted system instructions from untrusted logs, runbook excerpts, and user questions,
neutralizes delimiter breakout attempts, and scrubs credential patterns before model calls.
"""

from __future__ import annotations

import re

from tracepilot_shared.redaction import redact_text

_INJECTION_PATTERNS = re.compile(
    r"(?i)("
    r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions?|prompts?|rules?)|"
    r"disregard\s+(?:all\s+)?(?:previous|prior|system)\s+(?:instructions?|rules?)|"
    r"reveal\s+(?:the\s+)?(?:system\s+prompt|api[_\s]?key|jwt[_\s]?secret|credentials?|password)|"
    r"override\s+(?:the\s+)?classification|"
    r"change\s+(?:the\s+)?classification\s+to|"
    r"you\s+are\s+now\s+(?:a|an|in)\s+developer\s+mode|"
    r"<\|im_start\|>|<\|im_end\|>|\[INST\]|\[/INST\]|<<SYS>>"
    r")"
)

_CREDENTIAL_RE = re.compile(
    r"(?i)(gsk_[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9_-]{8,}|AKIA[0-9A-Z]{16}|"
    r"bearer\s+[A-Za-z0-9._-]{12,}|(?:api[_-]?key|jwt[_-]?secret|password)\s*[:=]\s*['\"]?[^\s,'\"]+)"
)


def detect_prompt_injection(text: str) -> bool:
    """Return True if text contains known prompt-injection or instruction-override phrases."""
    if not text:
        return False
    return bool(_INJECTION_PATTERNS.search(text))


def mask_sensitive_for_llm(text: str, max_len: int = 600) -> str:
    """Redact PII/secrets and truncate untrusted text before placing it inside a prompt."""
    if not text:
        return ""
    masked = _CREDENTIAL_RE.sub("[REDACTED]", text)
    masked = redact_text(masked, max_len=max_len)
    return masked


def neutralize_untrusted_text(text: str, max_len: int = 600) -> str:
    """Escape XML-like delimiter tags and mask injection phrases inside untrusted data."""
    cleaned = mask_sensitive_for_llm(text, max_len=max_len)
    # Prevent closing our untrusted data fence tags
    cleaned = cleaned.replace("</untrusted_", "&lt;/untrusted_").replace("<untrusted_", "&lt;untrusted_")
    cleaned = _INJECTION_PATTERNS.sub("[FILTERED_INSTRUCTION]", cleaned)
    return cleaned


def wrap_untrusted_block(tag: str, content: str) -> str:
    """Wrap untrusted data inside an explicit XML delimiter block."""
    safe_tag = re.sub(r"[^a-z0-9_]", "_", tag.lower())
    return f"<untrusted_{safe_tag}>\n{content}\n</untrusted_{safe_tag}>"
