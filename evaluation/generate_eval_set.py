"""Seeded 100-case evaluation dataset generator (8x10 failure classes + 10 healthy + 10 inconclusive).

The expected-label manifest is stored separately under evaluation/answers/manifest.json
and is never readable by the worker pipeline.
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CASES_DIR = BASE_DIR / "cases"
ANSWERS_FILE = BASE_DIR / "answers" / "manifest.json"

FAILURE_SPECS = [
    ("rate_limit", {"status": 429, "retry_after_s": 30}),
    ("auth_rejected", {"status": 401}),
    ("upstream_503", {"status": 503, "dependency": "upstream-api"}),
    ("request_timeout", {"error_code": "TIMEOUT"}),
    ("dns_name_error", {"error_code": "DNS_NXDOMAIN"}),
    ("tcp_refused", {"error_code": "ECONNREFUSED"}),
    ("tls_cert_error", {"error_code": "CERT_VERIFY_FAILED"}),
    ("db_pool_timeout", {"error_code": "POOL_TIMEOUT"}),
]

SERVICES = ["support-bot", "billing-api", "search-svc", "auth-gateway", "checkout-bot"]


def generate_eval_suite(seed: int = 20261228) -> None:
    rng = random.Random(seed)
    CASES_DIR.mkdir(parents=True, exist_ok=True)
    ANSWERS_FILE.parent.mkdir(parents=True, exist_ok=True)

    manifest: list[dict] = []
    idx = 0

    def write_case(expected: str, records: list[dict], service: str, start: datetime, end: datetime, note: str = "") -> None:
        nonlocal idx
        idx += 1
        cid = f"EVAL-{idx:03d}"
        out = CASES_DIR / f"{cid}.jsonl"
        with out.open("w", encoding="utf-8", newline="\n") as fh:
            for r in records:
                fh.write(json.dumps(r, separators=(",", ":")) + "\n")
        manifest.append({
            "case_id": cid,
            "file": out.name,
            "service": service,
            "window_start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "window_end": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "expected_label": expected,
            "note": note,
        })

    # 80 labelled failure cases (8 categories x 10 cases)
    for cls_name, signal in FAILURE_SPECS:
        for variant in range(10):
            svc = rng.choice(SERVICES)
            start = datetime(2026, 12, 20, 8, 0, 0, tzinfo=timezone.utc) + timedelta(hours=idx)
            end = start + timedelta(minutes=5)
            total = rng.randint(15, 60)
            # Dominant failure share between 75% and 100% of failures
            n_fail = rng.randint(6, max(6, total // 2))
            n_dom = max(n_fail - 1, int(n_fail * rng.uniform(0.78, 1.0)))
            if n_dom < n_fail and n_dom / n_fail < 0.70:
                n_dom = n_fail
            records = []
            for a in range(total):
                ts = start + timedelta(seconds=rng.randint(0, 290))
                base = {
                    "ts": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "service": svc,
                    "attempt_id": f"e-{idx:03d}-{a:03d}",
                    "latency_ms": rng.randint(80, 900),
                    "peer": "api.example",
                }
                if a < n_dom:
                    base.update(signal)
                elif a < n_fail:
                    # Minor noise failure
                    other_cls, other_sig = rng.choice([s for s in FAILURE_SPECS if s[0] != cls_name])
                    base.update(other_sig)
                else:
                    base["status"] = 200
                records.append(base)
            # Inject occasional identical duplicate
            if variant % 3 == 0:
                records.append(dict(records[0]))
            write_case(cls_name, records, svc, start, end, note=f"variant={variant}")

    # 10 healthy controls
    for variant in range(10):
        svc = rng.choice(SERVICES)
        start = datetime(2026, 12, 22, 8, 0, 0, tzinfo=timezone.utc) + timedelta(hours=variant)
        end = start + timedelta(minutes=5)
        total = rng.randint(20, 50)
        records = [
            {
                "ts": (start + timedelta(seconds=rng.randint(0, 290))).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "service": svc,
                "attempt_id": f"h-{variant:02d}-{a:03d}",
                "status": 200,
                "latency_ms": rng.randint(90, 280),
            }
            for a in range(total)
        ]
        write_case("healthy", records, svc, start, end)

    # 10 inconclusive mixed-signal / low-count cases
    for variant in range(10):
        svc = rng.choice(SERVICES)
        start = datetime(2026, 12, 24, 8, 0, 0, tzinfo=timezone.utc) + timedelta(hours=variant)
        end = start + timedelta(minutes=5)
        records = []
        if variant < 2:
            # Below minimum failure count (2 failures)
            for a in range(2):
                records.append({
                    "ts": (start + timedelta(seconds=a * 10)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "service": svc,
                    "attempt_id": f"inc-{variant}-{a}",
                    "status": 429,
                })
            for a in range(10):
                records.append({
                    "ts": (start + timedelta(seconds=30 + a * 5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "service": svc,
                    "attempt_id": f"inc-ok-{variant}-{a}",
                    "status": 200,
                })
        else:
            # 50/50 or 60/40 mixed failures (< 70% threshold)
            s1, sig1 = FAILURE_SPECS[variant % len(FAILURE_SPECS)]
            s2, sig2 = FAILURE_SPECS[(variant + 3) % len(FAILURE_SPECS)]
            n1, n2 = (6, 4) if variant % 2 == 0 else (5, 5)
            for a in range(n1):
                r = {"ts": (start + timedelta(seconds=a * 8)).strftime("%Y-%m-%dT%H:%M:%SZ"), "service": svc, "attempt_id": f"m1-{variant}-{a}"}
                r.update(sig1)
                records.append(r)
            for a in range(n2):
                r = {"ts": (start + timedelta(seconds=100 + a * 8)).strftime("%Y-%m-%dT%H:%M:%SZ"), "service": svc, "attempt_id": f"m2-{variant}-{a}"}
                r.update(sig2)
                records.append(r)
        write_case("inconclusive", records, svc, start, end)

    ANSWERS_FILE.write_text(json.dumps({"seed": seed, "total": len(manifest), "cases": manifest}, indent=2), encoding="utf-8")
    print(f"Generated {len(manifest)} evaluation cases (seed={seed}) -> {CASES_DIR}")


if __name__ == "__main__":
    generate_eval_suite()
