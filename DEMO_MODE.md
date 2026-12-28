# TracePilot — Recruiter-Friendly Demo Mode (Phase 6A)

TracePilot includes an isolated, zero-API-key **Demo Mode** powered by reproducible synthetic datasets and strict server-side enforcement.

---

## 1. Curated Synthetic Scenarios (7 Total)

Generated deterministically by [generate_samples.py](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/samples/generate_samples.py) and listed in [manifest.json](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/samples/manifest.json):

| Sample ID | Service | Classification | Summary |
| --- | --- | --- | --- |
| `INC-042` | `support-bot` | `rate_limit` | 200 attempts, 150 HTTP 429 (75%), `a-058` `Retry-After: 30s`, optional TCP handshake `.pcap` |
| `SAMPLE-SERVER-503` | `payment-gateway` | `upstream_503` | 50 attempts, 42 HTTP 503 (84%) against `ledger-service` |
| `SAMPLE-AUTH-401` | `auth-proxy` | `auth_rejected` | 40 attempts, 34 HTTP 401 (85%) after credential rotation |
| `SAMPLE-DNS-NXDOMAIN` | `search-api` | `dns_name_error` | 40 attempts, 32 `DNS_NXDOMAIN` (80%) resolving `search-index.internal` |
| `SAMPLE-TIMEOUT` | `checkout-bot` | `request_timeout` | 40 attempts, 32 `TIMEOUT` (4.6–6.4 s latency) against `shipping.internal` |
| `SAMPLE-HEALTHY` | `support-bot` | `healthy` | 50 HTTP 200 attempts, zero failures |
| `SAMPLE-AMBIGUOUS` | `checkout-bot` | `inconclusive` | 6 HTTP 503 + 4 `TIMEOUT` (60% leading share < 70% threshold) |

Every card and table row explicitly marks these records **`synthetic`**.

---

## 2. Server-Side Security & Isolation Controls

All demo protections are enforced on the **FastAPI backend** (never relying on UI hiding alone):

1. **Isolated Guest Accounts (`POST /api/v1/sessions`, `mode="guest"`):** Creates a unique ephemeral user with `role="guest"` and `sample_only=True`.
2. **Private Uploads Blocked (`403 GUEST_SAMPLE_ONLY`):** Guest sessions cannot upload `.jsonl` or `.pcap` files (`backend/app/routes/cases.py`). Setting `UPLOAD_MODE=sample_only` disables uploads globally (`403 UPLOADS_DISABLED`).
3. **Zero Paid / Unrestricted External AI Calls:** When `user.role == "guest"`, `POST /api/v1/cases` clamps `requested_provider` server-side to `"disabled"`, executing the deterministic rules-only pipeline + ML anomaly detection + ChromaDB runbook citations instantaneously with zero paid API cost.
4. **Administrative Metrics Blocked (`403 DEMO_ADMIN_RESTRICTED`):** `GET /api/v1/monitoring/health` rejects guest accounts, and `NavRail.tsx` hides the **System Health** tab for guests.
5. **Cross-Owner Isolation (`404`):** Guest sessions cannot view, query, or delete any other user's investigations (verified in `tests/test_phase6a_demo_isolation.py`).
6. **Resource Limits Preserved:** Sliding-window rate limiting (`auth` `30/min`, `api` `300/min`) and max `2` concurrent active investigations per owner apply to guest sessions as well.
7. **Normal Workspace Mode Unchanged:** Registered/signed-in users retain full private upload support (strictly routed to local Ollama), full Hybrid AI provider routing (`Ollama`, `Groq` for synthetic samples, `Auto`, `Compare Both`), and authenticated System Health access.
