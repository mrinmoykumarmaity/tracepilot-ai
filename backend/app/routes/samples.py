"""Public metadata for curated synthetic sample cases."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter

from app.config import get_settings

router = APIRouter(prefix="/samples", tags=["samples"])


def load_sample_manifest() -> list[dict]:
    path = Path(get_settings().samples_manifest)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("samples", [])


@router.get("")
def list_samples():
    samples = load_sample_manifest()
    return {
        "upload_mode": get_settings().upload_mode,
        "samples": [
            {
                "sample_id": s["sample_id"],
                "title": s["title"],
                "description": s["description"],
                "service": s["service"],
                "window_start": s["window_start"],
                "window_end": s["window_end"],
                "has_pcap": bool(s.get("pcap_file")),
                "synthetic": bool(s.get("synthetic", True)),
                "tags": s.get("tags", []),
            }
            for s in samples
        ],
    }
