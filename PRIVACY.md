# TracePilot — Data Privacy & AI Boundary Policy

## 1. Core Privacy Guarantee
**Private uploaded logs and PCAP-derived data never leave the local host.**

- The server derives `Source.BUILTIN_SAMPLE` strictly from the database `is_sample` flag **and** membership in the bundled `samples/manifest.json` allowlist — never from client flags or request headers.
- Any uploaded investigation (`Source.PRIVATE`) is forced to local **Ollama** (or deterministic rules-only fallback). Requests specifying `groq` or `compare` for private data are overridden server-side with `fallback_reason="groq_blocked_for_private_data"` and `dual_router.notice="private_local_only"`.
- This policy applies uniformly across:
  - Report generation (LangGraph workflow)
  - Provider retries & fallback
  - Incident-specific AI chatbot follow-ups
  - ChromaDB retrieval (Chroma stores **reviewed runbooks `R01`–`R08` only** — zero incident logs or private records are ever indexed into ChromaDB)

## 2. Redaction & Minimization
- Field-allowlist log parsing drops arbitrary unapproved payload fields.
- Sensitive strings (API keys, Bearer tokens, emails, raw IPs, query-string parameters) are redacted before persistence or prompt assembly.
- Operational JSON logs never print raw user prompts, LLM responses, tokens, uploaded files, or credentials.

## 3. Data Retention & Deletion
- Raw uploaded files use randomized object keys under `PRIVATE_STORAGE_DIR` and are deleted after terminal processing (max 24-hour TTL).
- Derived cases expire after 7 days (configurable).
- Explicit `DELETE /api/v1/cases/{id}` immediately revokes access (`404`) and cascades deletion across `jobs`, `uploads`, `evidence`, `citations`, `reports`, `chat_messages`, `provider_metrics`, `anomaly_results`, and `anomaly_features`.

## 4. External AI Scope (Groq)
- Groq is **opt-in** (`GROQ_ENABLED=true` + `GROQ_API_KEY`) and permitted **strictly for bundled synthetic sample cases** (`INC-042`, `SAMPLE-HEALTHY`, `SAMPLE-AMBIGUOUS`).
- No paid Groq evaluation batches are run automatically.
