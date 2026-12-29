# TracePilot — 30 Technical Interview Questions & Answers

## Architecture & System Design
1. **Why separate the FastAPI API and Python worker daemon?**  
   Long-running log parsing, PCAP inspection, ML scoring, and 20–30 s local Ollama inference would block HTTP workers and time out browsers. A dedicated worker claims jobs asynchronously via transactional leases while FastAPI returns `202 Accepted` immediately.
2. **Why rules-first instead of letting an LLM classify incidents?**  
   LLMs can hallucinate counts and drift classifications across prompts. Computing exact counts, failure rates, timeline buckets, and the 8 canonical classes in Python guarantees reproducibility (`100%` on 100 synthetic cases) and keeps the LLM strictly grounded in explanation.
3. **How does TracePilot handle mixed/unclear incidents?**  
   If no single failure class hits the `70%` dominance threshold (or fewer than `3` failures occur), the classifier abstains and emits `inconclusive` with competing signal shares (e.g., `SAMPLE-AMBIGUOUS`).
4. **How do you guarantee idempotency on `POST /api/v1/cases`?**  
   An owner-scoped `(owner_id, idem_key)` unique constraint plus a SHA-256 request fingerprint. Replaying the same payload returns the existing case (`202`); reusing a key with a different payload returns `409 Conflict`.
5. **How does TracePilot support both MySQL 8.4 and SQLite?**  
   SQLAlchemy 2.0 + Alembic migrations (`0001`–`0004`). Where dialects differ (e.g., `SELECT ... FOR UPDATE SKIP LOCKED` on MySQL vs. conditional `UPDATE` on SQLite), queue and quota layers branch explicitly on `settings.is_mysql`.

## Worker Reliability & Concurrency
6. **How do you prevent duplicate job processing with multiple workers?**  
   MySQL uses `SELECT ... FOR UPDATE SKIP LOCKED`; SQLite uses atomic conditional `UPDATE ... WHERE state = :expected AND tries = :expected`. Only one worker gets `rowcount == 1`.
7. **How does lease recovery work if a worker crashes mid-job?**  
   Jobs carry a `15 s` renewable lease (`heartbeat` every `5 s`). If a worker dies, another worker reclaims the job once `lease_expires_at <= now` within its `60 s` deadline (`1` retry max; exponential backoff helper).
8. **How do you stop a deleted case's late worker from publishing a report?**  
   `publish_report_atomic` re-reads fresh committed DB state (`expire_all()`), checks `deleted_at IS NULL`, verifies matching `lease_token`, checks lease expiration, and confirms no `Report` row already exists inside one transaction.
9. **How did you fix cross-container worker health monitoring?**  
   The worker writes a timestamp to `<private_storage_dir>/.worker_heartbeat` on the shared volume (both in the main loop and inside the `5 s` lease-renewal thread), so the API reads live heartbeat age across container boundaries.
10. **How do you enforce AI quotas across BOTH API and worker processes?**  
    Phase 7 upgraded the in-process lock to a SQL-backed `ai_quota_buckets` table (`0004_ai_quota_buckets`). MySQL uses `SELECT ... FOR UPDATE` ordered by `bucket_key` (deadlock-free); SQLite uses atomic conditional `UPDATE`s. Verified with 6 concurrent OS processes.

## AI, LangGraph & RAG
11. **What are the 9 nodes in TracePilot's LangGraph workflow?**  
    Incident Investigation → Log Analysis → Network Analysis → Anomaly Detection → RAG Retrieval → Root Cause Analysis → Recommendation → Evidence Verification → Report Generation.
12. **How do you eliminate duplicate LLM calls between `tracepilot_dual` and LangGraph?**  
    The Root Cause Analysis agent executes a single pass per selected provider (`Compare Both` = 1 Groq + 1 Ollama in parallel via `ThreadPoolExecutor`) and builds the `tracepilot_dual`-compatible summary from those exact captured runs.
13. **How does automatic fallback work?**  
    If Groq fails (timeout, HTTP error, invalid JSON, schema error, or fabricated citation), LangGraph routes to `fallback_ollama`. If Ollama also fails validation, the Evidence Verification agent retains the verified deterministic `rules_only` template.
14. **How do you validate structured LLM outputs?**  
    Strict Pydantic (`AIExplanationDraft` with `extra="forbid"`), checking `classification == expected`, every `evidence_id` exists in the evidence store, every `guide_ref` exists in retrieved runbooks, and every `action_code` matches the fixed allowed code for that class.
15. **Why ChromaDB for RAG, and what if embeddings fail?**  
    Runbooks (`R01`–`R08`) are chunked and embedded locally with `ollama:nomic-embed-text` into persistent ChromaDB. If Chroma is unavailable or empty, retrieval falls back cleanly to exact class lookup from SQL `guide_chunks`.
16. **How did you cut local Ollama latency?**  
    Compacted JSON prompt serialization, trimmed evidence/runbook excerpt lengths, and bounded `num_predict=260` + `num_ctx=1536` with `keep_alive="10m"`. Direct warm `/api/generate` `p95` measured `20.36 s` (`n=4`), and live Docker `INC-042` AI latency dropped `26.46 s → 21.55 s` (`-18.6%`).
17. **What prompt-injection defenses did you implement?**  
    All untrusted log lines, facts, and retrieved runbook text are wrapped in XML `<untrusted_*>` delimiters with instruction neutralization and regex secret scrubbing; system instructions explicitly treat XML blocks as passive data.

## Machine Learning & Evaluation
18. **Why keep Isolation Forest separate from root-cause classification?**  
    Anomaly detection asks *"Is this traffic window unusual relative to healthy baselines?"* while classification asks *"Which specific failure pattern caused it?"* Mixing them breaks explainability and prevents independent tuning.
19. **How did you prevent data leakage in ML evaluation?**  
    Three strictly separated datasets with distinct seeds: `baseline_train.csv` (healthy-only, `41001`), `calibration.csv` (threshold tuning only, `42002`), `eval_anomaly.csv` (`43003`), plus a fresh independent `independent_validation_v2.csv` (`91827364`, 270 windows).
20. **Why did `RobustScaler` produce identical results to `StandardScaler`?**  
    Isolation Forest builds axis-aligned random splits, which are invariant to monotonic per-feature affine scaling. That disproved the hypothesis that `StandardScaler` caused the `14%` FPR.
21. **How did `iforest-v1.2.0` reduce FPR from `56.67%` to `0.00%` on independent validation?**  
    Adding a domain-pattern validation gate (`score < threshold AND len(patterns) > 0`) suppressed all 34 ungrounded false alarms on healthy and noisy-healthy windows while preserving `197/197` true detections.
22. **What is the biggest weakness of `iforest-v1.2.0`?**  
    All evaluations are synthetic, and **`dns_failures` achieved only `20/30` (`66.7%`)** because milder DNS failure windows did not cross `-0.036393`. Real production needs service-specific healthy baselines and DNS-specific features.
23. **Why should raw Isolation Forest scores never be shown as probabilities?**  
    `decision_function` outputs signed relative boundary distances (negative = more isolated), not calibrated posterior probabilities.

## Security, Privacy & Frontend
24. **How do you guarantee private logs never reach Groq?**  
    Triple-enforced boundary: API route, `tracepilot_dual` router, and AI adapter all check server-derived `is_sample` / `Source.BUILTIN_SAMPLE` (never trusting client flags) across investigation, retries, fallback, and chatbot.
25. **How does Guest Access stay safe on the public internet?**  
    When `UPLOAD_MODE=sample_only`, the backend returns `403` on registration, password login, private uploads, `/monitoring/health`, and `/ai/rag/reindex`, isolates guests with `404` ownership checks, and applies SQL-backed daily AI quotas.
26. **How do you harden JWT authentication?**  
    Argon2id password hashing, password strength validation, HS256 JWTs enforcing signature, `exp`, `iat`, `iss`, `aud`, and `role`, plus `validate_production_config()` refusing default/short secrets in production.
27. **How is the Incident AI Chatbot protected against XSS?**  
    It uses a custom pure-React Markdown subset renderer (`**bold**`, `` `code` ``, bullet lists) with zero `dangerouslySetInnerHTML`.
28. **How did you avoid dark-mode flash and reduce initial JS bundle size?**  
    An inline pre-paint script in `index.html` applies `html.dark` from `localStorage` before React mounts. Route-level `React.lazy` splits `WorkspacePage`, `AnalyticsPage`, `CaseDetailPage`, and Recharts (`charts.js`) out of the landing bundle.
29. **Why did you test across 6 viewports with Playwright instead of just resizing manually?**  
    Automated headless Chromium assertions verify `scrollWidth <= innerWidth` across `1920×1080`, `1440×900`, `1366×768`, `768×1024`, `390×844`, and `360×800`, catch console/page errors, verify real PDF downloads (`%PDF`), and capture repeatable visual artifacts.
30. **What would you change before scaling TracePilot to multi-region production?**  
    Move rate limiting from in-memory to Redis/API gateway, add managed TLS + secrets manager, run scheduled MySQL backups with host disk alerts, collect real production healthy baselines for Isolation Forest, and consider a managed async broker (e.g., SQS/Celery) at very high concurrency.
