"""Async adapter for a server-side worker. Requires Python 3.10+."""
import asyncio
import json
import math
import os
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
LOCAL = {"http://127.0.0.1:11434", "http://localhost:11434", "http://[::1]:11434"}
LABELS = frozenset(("rate_limit", "auth_rejected", "upstream_503", "request_timeout",
                    "dns_name_error", "tcp_refused", "tls_cert_error", "db_pool_timeout",
                    "healthy", "inconclusive"))


class Source(Enum):
    PRIVATE = "private"
    BUILTIN_SAMPLE = "builtin_sample"


@dataclass(frozen=True)
class Facts:
    classification: str
    attempts: int
    failed: int

    def __post_init__(self):
        if type(self.classification) is not str or self.classification not in LABELS:
            raise ValueError("Unsupported classification")
        if (type(self.attempts) is not int or type(self.failed) is not int
                or not 0 <= self.failed <= self.attempts <= 50000 or not self.attempts):
            raise ValueError("Invalid attempt counts")
        if (self.failed == 0) != (self.classification == "healthy"):
            raise ValueError("Inconsistent classification")


def settings():
    # Explicit project-root path so starting the worker elsewhere does not change it.
    values = dotenv_values(ROOT / ".env", encoding="utf-8-sig", interpolate=False)
    return {**{k: v for k, v in values.items() if v is not None}, **os.environ}


def enabled(value):
    return str(value).strip().lower() in {"true", "1", "yes", "on"}


def request_data(provider, facts, cfg):
    # Deliberately omit all user text, addresses, hostnames, runbooks and API tokens.
    facts_json = json.dumps({"classification": facts.classification,
                             "attempts": facts.attempts, "failed": facts.failed})
    messages = [
        {"role": "system", "content": (
            "Explain only the supplied observed failure category in one short sentence. "
            "Return JSON with two strings, classification and explanation. Copy the label "
            "exactly. Do not invent underlying causes, numbers, evidence or fixes. "
            "For inconclusive say evidence is insufficient. For healthy say no failures were seen.")},
        {"role": "user", "content": facts_json},
    ]
    schema = {"type": "object", "properties": {
        "classification": {"type": "string", "enum": [facts.classification]},
        "explanation": {"type": "string"}},
        "required": ["classification", "explanation"], "additionalProperties": False}
    if provider == "ollama":
        base = cfg.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        model = cfg.get("OLLAMA_MODEL", "llama3.2")
        # Pin this adapter to locally installed Llama 3.2 tags on loopback.
        if base not in LOCAL or model not in {"llama3.2", "llama3.2:latest", "llama3.2:1b", "llama3.2:3b"}:
            raise ValueError("Local-only model or address required")
        return base + "/api/chat", {}, {
            "model": model, "messages": messages, "stream": False, "format": schema,
            "options": {"temperature": 0, "num_predict": 192}}
    if provider != "groq":
        raise ValueError("Unknown provider")
    model = cfg.get("GROQ_MODEL", "openai/gpt-oss-20b")
    return GROQ_URL, {"Authorization": "Bearer " + cfg["GROQ_API_KEY"].strip()}, {
        "model": model, "messages": messages, "stream": False, "max_completion_tokens": 1024,
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "incident_summary", "strict": True, "schema": schema}}}


async def _call(provider, facts, source, cfg, timeout, client):
    start = time.perf_counter()
    status = {"provider": provider, "ok": False}
    if provider == "groq":
        if source is not Source.BUILTIN_SAMPLE:
            return {**status, "error": "private_local_only"}
        if not enabled(cfg.get("GROQ_ENABLED")) or not cfg.get("GROQ_API_KEY", "").strip():
            return {**status, "error": "groq_disabled_or_key_missing"}
    try:
        url, headers, payload = request_data(provider, facts, cfg)
        response = await asyncio.wait_for(client.post(url, json=payload, headers=headers,
                                                     timeout=timeout), timeout=timeout)
        if response.status_code != 200:
            status["error"] = f"http_{response.status_code}"
        else:
            data = response.json()
            if provider == "groq":
                message = data["choices"][0]["message"]["content"]
            else:
                message = data["message"]["content"]
            obj = json.loads(message)
            if (not isinstance(obj, dict) or set(obj) != {"classification", "explanation"}
                    or obj["classification"] != facts.classification
                    or not isinstance(obj["explanation"], str)
                    or not 1 <= len(obj["explanation"].strip()) <= 500):
                raise ValueError("Invalid explanation")
            status.update(ok=True, model=payload["model"], draft=obj["explanation"].strip())
    except (asyncio.TimeoutError, httpx.TimeoutException):
        status["error"] = "timeout"
    except httpx.RequestError:
        status["error"] = "connection_error"
    except (ValueError, TypeError, IndexError, KeyError, UnicodeError):
        status["error"] = "invalid_config_or_response"
    status["elapsed_ms"] = round((time.perf_counter() - start) * 1000)
    return status


async def analyse(facts: Facts, *, source=Source.PRIVATE, mode=None, budget_seconds=25.0):
    """Derive source on the server. Never trust a sample flag from a browser or file.

    The authoritative finding is unchanged. Each successful provider returns an
    unverified draft for review by the application's existing evidence verifier.
    """
    if type(facts) is not Facts:
        raise TypeError("Pass a validated Facts instance")
    cfg = settings()
    summary = {"classification": facts.classification, "attempts": facts.attempts,
               "failed": facts.failed, "results": [], "mode": "rules_only"}
    if not enabled(cfg.get("AI_ENABLED")):
        return {**summary, "reason": "ai_disabled"}
    mode = mode or cfg.get("AI_PROVIDER", "ollama")
    if mode == "disabled":
        return {**summary, "reason": "ai_disabled"}
    if mode not in {"ollama", "groq", "auto", "compare"}:
        raise ValueError("Use ollama, groq, auto or compare")
    if source is not Source.BUILTIN_SAMPLE:
        if mode in {"groq", "compare"}:
            summary["notice"] = "private_local_only"
        mode = "ollama"
    try:
        configured = float(cfg.get("AI_TIMEOUT_SECONDS", "25"))
        if not math.isfinite(configured) or not math.isfinite(budget_seconds):
            raise ValueError
        budget = min(configured, budget_seconds, 50.0)
    except (ValueError, TypeError):
        return {**summary, "reason": "invalid_timeout"}
    if budget <= 0:
        return {**summary, "reason": "no_time_remaining"}
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
        async def run(name, seconds):
            return await _call(name, facts, source, cfg, seconds, client)
        if mode == "compare":
            results = await asyncio.gather(run("ollama", budget), run("groq", budget))
        elif mode == "auto":
            start = time.monotonic()
            results = [await run("groq", min(8.0, budget / 2))]
            left = budget - (time.monotonic() - start)
            if not results[0]["ok"] and left > 0:
                results.append(await run("ollama", left))
        else:
            results = [await run(mode, budget)]
    good = [x["provider"] for x in results if x["ok"]]
    summary.update(mode="compare" if len(good) == 2 else good[0] if good else "rules_only",
                   results=results)
    return summary
