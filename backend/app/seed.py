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
