"""Idempotent seed script for demo accounts, reviewed versioned runbooks, and sample files."""

from __future__ import annotations

import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
for p in (PROJECT_ROOT / "shared", PROJECT_ROOT / "backend", PROJECT_ROOT / "worker"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal, init_db_tables
from app.models import GuideChunk, User
from app.security import hash_password


def _parse_runbook_markdown(path: Path) -> list[dict]:
    """Split a runbook markdown file by level-2 heading (`## N. Title`) into versioned chunks."""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    meta: dict[str, str] = {}
    body_lines: list[str] = []
    in_body = False
    for line in lines:
        if not in_body and line.startswith("## "):
            in_body = True
        if not in_body:
            if ":" in line and not line.startswith("#"):
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        else:
            body_lines.append(line)

    runbook_id = meta.get("runbook_id", path.stem.split("_")[0])
    version = meta.get("version", "v1")
    failure_class = meta.get("class", "unknown")

    chunks: list[dict] = []
    current_section = None
    current_heading = None
    current_buf: list[str] = []

    def _flush():
        if current_section is None:
            return
        body = "\n".join(current_buf).strip()
        if not body:
            return
        guide_ref = f"{runbook_id}:{version}:s{current_section}"
        chunks.append(
            {
                "guide_ref": guide_ref,
                "runbook_id": runbook_id,
                "version": version,
                "section": current_section,
                "failure_class": failure_class,
                "heading": current_heading or f"Section {current_section}",
                "text": body,
                "index_key": f"{runbook_id}_{version}_s{current_section}",
                "is_active": True,
            }
        )

    for line in body_lines:
        match = re.match(r"^##\s+(\d+)\.\s*(.+)$", line.strip())
        if match:
            _flush()
            current_section = match.group(1)
            current_heading = match.group(2).strip()
            current_buf = []
        else:
            current_buf.append(line)
    _flush()
    return chunks


def seed_all(db=None) -> dict[str, int]:
    """Idempotently seed two demo accounts and all reviewed runbook chunks."""
    init_db_tables()
    settings = get_settings()
    owns_session = db is None
    session = db or SessionLocal()
    counts = {"users_added": 0, "guides_added": 0}

    try:
        # Demo users (password hashes created with Argon2id; demo credentials documented in README)
        demo_users = [
            ("user-alice", "alice@tracepilot.demo", "TracePilot!Alice2026", "user"),
            ("user-bob", "bob@tracepilot.demo", "TracePilot!Bob2026", "user"),
        ]
        for uid, login, pw, role in demo_users:
            existing = session.scalar(select(User).where(User.login == login))
            if existing is None:
                session.add(
                    User(
                        id=uid,
                        login=login,
                        password_hash=hash_password(pw),
                        role=role,
                    )
                )
                counts["users_added"] += 1

        # Seed reviewed runbook chunks
        runbooks_dir = Path(settings.runbooks_dir)
        if runbooks_dir.exists():
            for md_file in sorted(runbooks_dir.glob("*.md")):
                for chunk in _parse_runbook_markdown(md_file):
                    existing = session.get(GuideChunk, chunk["guide_ref"])
                    if existing is None:
                        session.add(GuideChunk(**chunk))
                        counts["guides_added"] += 1
                    else:
                        existing.heading = chunk["heading"]
                        existing.text = chunk["text"]
                        existing.failure_class = chunk["failure_class"]
                        existing.is_active = True

        session.commit()

        # Phase 4: Idempotently register persisted ML model metadata & latest real evaluation runs
        try:
            import json
            from datetime import datetime, timezone
            from .models import EvaluationRun, MLModelVersion

            ml_dir = PROJECT_ROOT / "ml_models"
            for meta_file in sorted(ml_dir.glob("iso_forest_*.meta.json")):
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                ver = meta["version"]
                active_ptr = ml_dir / "active_model.json"
                is_active = False
                if active_ptr.exists():
                    is_active = json.loads(active_ptr.read_text(encoding="utf-8")).get("version") == ver
                existing_mv = session.get(MLModelVersion, ver)
                trained_dt = datetime.fromisoformat(meta["trained_at"].replace("Z", "+00:00")).astimezone(timezone.utc)
                if existing_mv is None:
                    session.add(
                        MLModelVersion(
                            version=ver,
                            algorithm=meta.get("algorithm", "IsolationForest"),
                            status=meta.get("status", "active"),
                            training_rows=int(meta.get("training_rows", 0)),
                            feature_names_json=meta.get("feature_names", []),
                            thresholds_json=meta.get("thresholds", {}),
                            metrics_json=meta.get("calibration_metrics", {}),
                            artifact_path=meta.get("artifact_path", ""),
                            train_sha256=meta.get("train_sha256"),
                            trained_at=trained_dt,
                            is_active=is_active,
                        )
                    )
                else:
                    existing_mv.is_active = is_active

            eval_file = PROJECT_ROOT / "evaluation" / "results.json"
            if eval_file.exists():
                er = json.loads(eval_file.read_text(encoding="utf-8"))
                if session.get(EvaluationRun, "eval-cls-seed-v1") is None and er.get("confusion_matrix"):
                    lat = er.get("latency_ms") or {}
                    session.add(
                        EvaluationRun(
                            id="eval-cls-seed-v1",
                            run_type="classification",
                            mode=er.get("mode", "rules_only"),
                            model_version="rules-v1.0.0",
                            total_cases=int(er.get("total_cases", 0)),
                            accuracy_pct=float(er.get("overall_accuracy_pct", er.get("failure_classification", {}).get("accuracy_pct", 0.0))),
                            precision_macro=er.get("precision_macro"),
                            recall_macro=er.get("recall_macro"),
                            f1_macro=er.get("f1_macro"),
                            fpr=er.get("fpr"),
                            fnr=er.get("fnr"),
                            citation_validity_pct=(er.get("citation_validity") or {}).get("pct"),
                            fallback_rate_pct=er.get("ai_fallback_rate_pct", 0.0),
                            avg_latency_ms=lat.get("avg"),
                            p50_latency_ms=lat.get("p50"),
                            p95_latency_ms=lat.get("p95"),
                            confusion_matrix_json=er.get("confusion_matrix", {}),
                            metrics_json=er,
                        )
                    )

            anom_eval_file = PROJECT_ROOT / "evaluation" / "anomaly_results.json"
            if anom_eval_file.exists():
                ae = json.loads(anom_eval_file.read_text(encoding="utf-8"))
                run_id = f"eval-anom-{ae.get('model_version', 'latest')}"
                if session.get(EvaluationRun, run_id) is None and ae.get("confusion_matrix"):
                    session.add(
                        EvaluationRun(
                            id=run_id,
                            run_type="anomaly",
                            mode="ml_held_out",
                            model_version=ae.get("model_version"),
                            total_cases=int(ae.get("total_windows", 0)),
                            accuracy_pct=float(ae.get("accuracy_pct", 0.0)),
                            precision_macro=ae.get("precision"),
                            recall_macro=ae.get("recall"),
                            f1_macro=ae.get("f1"),
                            fpr=ae.get("fpr"),
                            fnr=ae.get("fnr"),
                            citation_validity_pct=None,
                            fallback_rate_pct=0.0,
                            avg_latency_ms=ae.get("avg_latency_per_window_ms"),
                            p50_latency_ms=None,
                            p95_latency_ms=None,
                            confusion_matrix_json=ae.get("confusion_matrix", {}),
                            metrics_json=ae,
                        )
                    )
            session.commit()
        except Exception:
            session.rollback()

        # Ensure sample files exist
        samples_gen = PROJECT_ROOT / "samples" / "generate_samples.py"
        if not (Path(settings.samples_dir) / "inc_042.jsonl").exists() and samples_gen.exists():
            import importlib.util
            spec = importlib.util.spec_from_file_location("generate_samples", samples_gen)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                mod.generate_all()

        return counts
    finally:
        if owns_session:
            session.close()


if __name__ == "__main__":
    result = seed_all()
    print(f"Seed complete: {result}")
