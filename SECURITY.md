# TracePilot — Security Architecture & Controls

## 1. Authentication & Authorization
- **Password Hashing:** Argon2id (`argon2-cffi`) with per-user salted hashes.
- **Password Policy:** Minimum 8 characters, requires at least one letter and one digit, rejects common weak passwords (`password123`, `12345678`, `admin123`, etc.).
- **JWT Tokens:** HS256 signed with strict verification of `signature`, `exp`, `iat`, `iss`, `aud`, and `role` (`options={"require": ["sub", "iss", "aud", "exp", "iat", "role"]}`).
- **Authorization & Owner Isolation:** Every private case, evidence, report, PDF, chat history, anomaly, and historical-comparison route enforces `Case.owner_id == user.id`, returning `404` for cross-owner access (preventing ID enumeration).
- **Guest Sessions:** Strictly restricted to bundled synthetic sample investigations (`403` on private uploads).

## 2. API Hardening
- **Security Response Headers:** Applied on every HTTP response (`backend/app/main.py`):
  - `X-Frame-Options: DENY`
  - `X-Content-Type-Options: nosniff`
  - `Referrer-Policy: strict-origin-when-cross-origin`
  - `Permissions-Policy: camera=(), microphone=(), geolocation=()`
  - `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`
- **Rate Limiting:** In-process thread-safe sliding-window rate limiter (`backend/app/rate_limit.py`):
  - Auth endpoints (`/sessions`, `/sessions/register`): `30 req/min` per IP
  - General `/api/*` routes: `300 req/min` per IP
  - Returns `HTTP 429` with `Retry-After`, `X-RateLimit-Limit`, and `X-RateLimit-Remaining`.
  - *Note:* Single-process limiter; multi-replica production deployments should move rate limiting to Redis or the ingress/reverse proxy.
- **CORS:** Explicit origin allowlist (`CORS_ORIGINS`), methods (`GET`, `POST`, `DELETE`, `OPTIONS`), and headers; wildcard `*` rejected when `APP_ENV=production`.
- **Production Configuration Validator:** `Settings.validate_production_config()` refuses startup in `APP_ENV=production` with default/short `<32`-char `JWT_SECRET`, wildcard CORS, or `GROQ_ENABLED=true` without `GROQ_API_KEY`.
- **Safe Error Handling:** Unhandled exceptions return sanitized JSON (`INTERNAL_ERROR` + `request_id`), never stack traces, raw SQL, or secrets.
- **File Upload Guards:** Size limits (`10 MiB` JSONL / `50k` rows, `25 MiB` classic PCAP / `100k` packets), magic-byte validation rejecting PCAPNG and archives, and randomized storage keys.

## 3. AI Security & Prompt-Injection Defenses
- **Delimiter Isolation (`worker/app_worker/prompt_guard.py`):** All untrusted incident facts, evidence summaries, runbook excerpts, chat history, and questions are wrapped in explicit `<untrusted_*>` XML blocks with breakout-tag escaping.
- **Injection Neutralization:** Known instruction-override phrases (`ignore previous instructions`, `reveal api key`, `override classification`, `<|im_start|>`, etc.) are filtered before model invocation.
- **Structured Output Verification:** Pydantic `extra="forbid"` schemas reject unknown fields, changed classifications, fabricated evidence IDs, unapproved `guide_refs`, and unauthorized `action_codes`.
- **Secret Scrubbing:** Both prompts and structured JSON logs scrub `gsk_*`, `sk-*`, `AKIA*`, `Bearer *`, `api_key=...`, `jwt_secret=...`, and `password=...` substrings.
