# TracePilot — 5-Minute Live Demonstration Script

**Preparation:** Open `http://localhost:8081` (or the live HTTPS tunnel URL) at `1440×900` in a clean browser window.

---

### 0:00 – 0:45 · Problem & Landing Page
- Show the **Landing Page**: *"Investigate application incidents with AI and evidence."*
- Click through 2–3 tabs of the interactive `INC-042` preview (`Logs` → `Rules` → `ML Anomaly` → `Verified Report`).
- Key talking point: *"Most AI debugging tools pass raw logs to an LLM and hope it doesn't hallucinate. TracePilot computes exact counts and classifications deterministically first, keeps private logs local, and gates every AI claim against real evidence IDs."*

### 0:45 – 1:30 · Theme Toggle & Investigation Workspace
- Click **Dark Mode** toggle (show instant theme switch + persistence).
- Click **Launch TracePilot** (or **Open Workspace**).
- Point out the live provider bar (**Ollama**, **Groq**, **ChromaDB RAG**), the real DB-backed KPIs, the **7 synthetic scenarios** (`rate_limit`, `upstream_503`, `auth_rejected`, `dns_name_error`, `request_timeout`, `healthy`, `inconclusive`), and the **Guest Access** notice explaining sample-only access and daily AI limits.

### 1:30 – 2:45 · Run `INC-042` (`Compare Both`) & Evidence Drill-Down
- Select **`Compare Both`** and run **`INC-042`**.
- Walk through the result top-down:
  1. Exact deterministic counts (`200` attempts, `150` failures, `75%`, `rate_limit`).
  2. **Side-by-Side AI Comparison** — Groq (`openai/gpt-oss-20b`) vs local Ollama (`llama3.2`) with real latencies, tokens, verification badges, and clickable citations.
  3. **ML Anomaly Detection (`iforest-v1.2.0`)** — explain why the pattern gate cut false positives from `56.67% → 0.00%` (and honestly mention `dns_failures` `20/30` as a known limitation).
  4. Click minute `10:01 (36/40)` and inspect **`E02`** (`a-058`, `retry_after_s: 30`) + **`E03`** (PCAP handshake metadata without guessing encrypted HTTP status).

### 2:45 – 3:30 · 9-Agent LangGraph Trace, Chatbot & PDF Export
- Briefly scroll through the **9-node LangGraph workflow** showing single-pass execution.
- Click the suggested chatbot question **`What caused this incident?`**, highlight clickable `E01`/`E02` citations and the **Copy** button.
- Click **Download PDF** and open the generated report (`%PDF`).

### 3:30 – 4:15 · Analytics & Security Story
- Open **Analytics**: highlight live Recharts trends, Service × Root Cause heatmap, Anomaly Log, and the held-out **10×10 Confusion Matrix** (`100%` on 100 synthetic cases).
- Mention the **privacy & security boundaries**: private uploads locked strictly to local Ollama, `403` Guest Access restrictions, XML prompt-injection fences, and cross-process atomic SQL quota buckets.

### 4:15 – 5:00 · Architecture & Engineering Quality Wrap-Up
- Close with the **engineering proof points**: Docker Compose separation (MySQL 8.4, FastAPI, Python worker with cross-container heartbeats, React 19/Vite), **`96` automated tests** (including multi-process OS concurrency tests), **`92%` statement coverage**, and **`0 px` mobile overflow** across 6 viewports.
- Invite questions!
