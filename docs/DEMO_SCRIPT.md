# TracePilot 3-Minute Interview Walkthrough Script

## 0:00 — Show the Failure
1. Open `http://localhost:5173`. Emphasize that reviewers can click **Try sample incident** without creating an account, uploading private logs, or configuring an LLM API key.
2. Once `INC-042` finishes processing, point out the KPI strip: **200 unique attempts** (explicitly labelled *attempts*, not unique users — retries count as attempts), **150 HTTP 429 failures**, **50 HTTP 200 successes**, **75% failure rate**, and the **Rules-Only Mode** / **Synthetic Sample** badges.
3. Click the **10:01** bar (or `10:01` minute button). Show KPIs and redacted source rows filter together to **40 attempts, 36 failures, 4 successes**.

## 1:00 — Prove the Finding
1. Click **E01** (aggregate summary referencing lines 1–200 and first affected minute `10:01 UTC`).
2. Click **E02** (redacted **line 58**, attempt `a-058` at `10:01:25 UTC`, HTTP `429`, latency `182 ms`, `Retry-After: 30s`).
3. Click **E03** (optional classic PCAP metadata: synthetic TCP SYN handshake at `10:01:24 UTC`). Highlight the boundary: *packet metadata confirms a connection attempt, never an encrypted HTTP status*.
4. Point to **Recommended Next Steps** (`R01 · v1 · §2`) and the explicit limitation: *the exact quota limit is unknown*.
5. Click **Download PDF** and note the exported ReportLab PDF renders directly from the same stored report snapshot.

## 2:00 — Show Uncertainty, Privacy & Evaluation
1. Return to Workspace and run **SAMPLE-AMBIGUOUS**. Show **6 × `upstream_503` (60%)** vs **4 × `request_timeout` (40%)** → returns **`inconclusive`** (below 70% dominance threshold) and requests the **dependency log**.
2. Mention owner isolation (cross-owner routes return `404`), transactional leases (`SELECT ... FOR UPDATE SKIP LOCKED` on MySQL 8.4), and strict Pydantic verification rejecting fabricated AI citations or altered classifications.
3. Share the honest rules-only evaluation results from `evaluation/results.json` (100 seeded cases: 80/80 failure classes, 10/10 healthy, 10/10 inconclusive, 100% citation validity, p95 latency 13.24 ms in-process) and 81% automated statement coverage.
