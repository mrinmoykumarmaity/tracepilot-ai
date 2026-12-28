# TracePilot Architecture & Data Model

## System Boundaries

TracePilot enforces three architectural boundaries:

1. **Raw inputs stay isolated**: FastAPI validates headers, sizes, and magic bytes, then writes uploaded `.jsonl` and `.pcap` files to private storage under random keys before committing the `cases` and `jobs` rows together. Only the separate worker reads those files. Neither the browser nor any LLM receives raw payloads.
2. **Independent runbook index**: Reviewed, versioned troubleshooting guides (`runbooks/R01`–`R08`, `v1`) are stored in `guide_chunks` and optionally indexed into Chroma during setup. Private incident events are **never** inserted into the shared vector collection.
3. **Publish once atomically**: After deterministic classification, optional AI explanation, and strict Pydantic verification, the worker writes `evidence`, `citations`, `reports`, and marks `jobs.state = 'completed'` inside one DB transaction — only if its lease token remains valid and `cases.deleted_at IS NULL`.

## Architecture Diagram

```mermaid
flowchart LR
    Browser["React + Vite Dashboard<br/>(Upload, Poll, Filter, Cite)"] -->|HTTPS / REST + JWT| API["FastAPI Service<br/>(Auth, Intake, PDF Export)"]
    API --> DB["MySQL 8.4 (or SQLite local)<br/>cases, jobs, evidence, reports"]
    API --> Blob["Private Upload Storage<br/>(Random Keys, 24h max TTL)"]
    Worker["Separate Python Worker<br/>(15s Lease / 5s Heartbeat)"] -->|CLAIM SKIP LOCKED| DB
    Worker -->|READ| Blob
    Worker --> Parser["Isolated Parser<br/>JSONL + Scapy Classic PCAP"]
    Worker --> Rules["Deterministic Classifier<br/>8 Classes + Thresholds"]
    Worker --> RAG["Runbook Index<br/>Exact-class / Optional Chroma"]
    Worker --> LLM["Optional LangGraph Adapter<br/>Ollama / Opt-in Groq (synthetic)"]
    Worker -->|ATOMIC PUBLISH| DB
    API -->|ReportLab PDF| Browser
```

## Database Schema

| Table | Primary Key | Purpose & Key Constraints |
|---|---|---|
| `users` | `id` | Accounts with Argon2id `password_hash` and `role` (`user` / `guest`). Unique `login`. |
| `cases` | `id` | Immutable investigation metadata (`service`, `window_start`, `window_end`, `is_sample`). Unique `(owner_id, idem_key)` for idempotency. Indexed `(owner_id, created_at)` and `(deleted_at, purge_after)`. |
| `jobs` | `case_id` (FK) | Enforces 1 job per case. Tracks `state`, `stage`, `lease_token`, `lease_expires_at`, `heartbeat_at`, `tries`, `deadline_at`, `quality_json`, `stage_timings_json`. |
| `uploads` | `id` | Private file references (`kind`, random `object_key`, `bytes`, `sha256`, `expires_at`, `deleted_at`). |
| `evidence` | `(case_id, ref)` | Redacted aggregate (`E01`), representative line (`E02`), optional PCAP context (`E03`), and redacted `attempt_row` records indexed by `(case_id, event_ts)`. |
| `reports` | `case_id` (FK) | Enforces at most 1 published report per case. Stores validated JSON snapshot + rule/prompt/index/model versions. |
| `guide_chunks` | `guide_ref` | Versioned approved runbook sections (e.g. `R01:v1:s2`), filtered by `failure_class` and `is_active`. |
| `citations` | `(case_id, ordinal)` | Check constraint guarantees **exactly one target**: either `(case_id, evidence_ref)` or `guide_ref`. |

## REST API Quick Reference (`/api/v1`)

| Method | Path | Behavior |
|---|---|---|
| `POST` | `/sessions` | `{"mode":"guest"}` or `{"mode":"login","login":"...","password":"..."}` → short-lived JWT. |
| `GET` | `/samples` | Returns curated synthetic sample metadata and active `upload_mode`. |
| `POST` | `/cases` | Multipart (`sample_id` or `service`, `start`, `end`, `log_file`, optional `pcap_file`). Returns `202` with `status_url`. Owner-scoped `Idempotency-Key` returns `409` on payload mismatch. |
| `GET` | `/cases` | Owner-scoped list with cursor pagination and optional UTC `from` / `to` filters. |
| `GET` | `/cases/{id}` | Returns job state, stage, quality counts, and safe error messages (`404` on cross-owner or deleted). |
| `GET` | `/cases/{id}/report` | JSON by default; send `Accept: application/pdf` to stream the ReportLab PDF from the stored report. |
| `GET` | `/cases/{id}/evidence` | Filter by `evidence_id`, `kind`, `from`, `to`, `cursor`. |
| `POST` | `/cases/{id}/questions` | P1 cited case-specific Q&A with explicit scope warnings. |
| `DELETE` | `/cases/{id}` | `202` — immediately revokes access (`404`) and invalidates active leases; purges stored data within 15 minutes. |
