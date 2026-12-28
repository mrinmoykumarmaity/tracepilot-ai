"""ChromaDB RAG layer with Ollama embeddings (nomic-embed-text) and exact-class fallback.

Strict boundary: ONLY reviewed, versioned runbook chunks are indexed into ChromaDB.
Private incident events are NEVER inserted into the shared vector collection.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any, Optional

# Ensure ChromaDB anonymized telemetry stays disabled cleanly (prevents PostHog noise)
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from tracepilot_shared.constants import LIMITS, RUNBOOK_ACTIVE_VERSION
from app.config import get_settings
from app.models import GuideChunk

logger = logging.getLogger("tracepilot.rag")

COLLECTION_NAME = "tracepilot_runbooks"


def chunk_text_by_tokens(text: str, max_tokens: int = 350, overlap: int = 50) -> list[str]:
    """Approximate word/token chunker respecting max_tokens and overlap."""
    words = text.split()
    if len(words) <= max_tokens:
        return [text.strip()] if text.strip() else []
    chunks: list[str] = []
    step = max(1, max_tokens - overlap)
    for start in range(0, len(words), step):
        piece = " ".join(words[start : start + max_tokens]).strip()
        if piece:
            chunks.append(piece)
        if start + max_tokens >= len(words):
            break
    return chunks


def _tokenize(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9_]+", text.lower()) if len(w) > 2}


def _embed_with_ollama(texts: list[str], base_url: str, model: str, timeout_s: float = 10.0) -> list[list[float]]:
    """Compute embeddings using local Ollama (e.g. nomic-embed-text)."""
    url = base_url.rstrip("/") + "/api/embed"
    with httpx.Client(timeout=timeout_s) as client:
        resp = client.post(url, json={"model": model, "input": texts})
        if resp.status_code == 404:
            # Older Ollama fallback: /api/embeddings single-input loop
            vectors: list[list[float]] = []
            for t in texts:
                r2 = client.post(base_url.rstrip("/") + "/api/embeddings", json={"model": model, "prompt": t})
                r2.raise_for_status()
                vectors.append(r2.json()["embedding"])
            return vectors
        resp.raise_for_status()
        data = resp.json()
        return data["embeddings"]


_CHROMA_CLIENT_CACHE: dict[str, Any] = {}


def _make_client(persist_dir: Path):
    import chromadb  # type: ignore
    from chromadb.config import Settings as ChromaSettings  # type: ignore

    persist_dir.mkdir(parents=True, exist_ok=True)
    key = str(persist_dir.resolve())
    cached = _CHROMA_CLIENT_CACHE.get(key)
    if cached is not None:
        return cached
    client = chromadb.PersistentClient(
        path=key,
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    _CHROMA_CLIENT_CACHE[key] = client
    return client


def _get_chroma_collection(persist_dir: Path):
    client = _make_client(persist_dir)
    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def get_chroma_status() -> dict[str, Any]:
    """Return safe live status of ChromaDB vector store."""
    settings = get_settings()
    try:
        import chromadb  # type: ignore
    except ImportError:
        return {
            "installed": False,
            "ready": False,
            "collection": COLLECTION_NAME,
            "chunk_count": 0,
            "embedding_backend": "none",
            "reason": "chromadb_not_installed",
        }

    persist_dir = Path(settings.chroma_persist_dir)
    if not persist_dir.exists():
        return {
            "installed": True,
            "ready": False,
            "collection": COLLECTION_NAME,
            "chunk_count": 0,
            "embedding_backend": settings.ollama_embed_model,
            "reason": "not_indexed_yet",
        }

    try:
        client = _make_client(persist_dir)
        collection = client.get_collection(COLLECTION_NAME)
        count = int(collection.count())
        meta = collection.metadata or {}
        return {
            "installed": True,
            "ready": count > 0,
            "collection": COLLECTION_NAME,
            "chunk_count": count,
            "embedding_backend": meta.get("embedding_backend", "chroma_default"),
            "reason": None if count > 0 else "empty_collection",
        }
    except Exception as exc:
        return {
            "installed": True,
            "ready": False,
            "collection": COLLECTION_NAME,
            "chunk_count": 0,
            "embedding_backend": settings.ollama_embed_model,
            "reason": type(exc).__name__,
        }


def index_runbooks_to_chroma(db: Session, force_reindex: bool = False) -> dict[str, Any]:
    """Index active reviewed `guide_chunks` into persistent ChromaDB using Ollama embeddings when reachable."""
    try:
        import chromadb  # type: ignore
    except ImportError:
        return {"status": "skipped", "reason": "chromadb_not_installed", "indexed": 0}

    settings = get_settings()
    chunks = db.scalars(
        select(GuideChunk).where(GuideChunk.is_active.is_(True))
    ).all()
    if not chunks:
        return {"status": "empty", "indexed": 0}

    persist_dir = Path(settings.chroma_persist_dir)
    client = _make_client(persist_dir)

    ids = [ch.guide_ref for ch in chunks]
    docs = [f"{ch.heading}\n{ch.text}" for ch in chunks]
    metadatas = [
        {
            "runbook_id": ch.runbook_id,
            "version": ch.version,
            "section": ch.section,
            "failure_class": ch.failure_class,
            "is_active": True,
        }
        for ch in chunks
    ]

    # Prefer local Ollama nomic-embed-text embeddings (fast, zero PyTorch download)
    embeddings: Optional[list[list[float]]] = None
    backend = "chroma_default"
    try:
        embeddings = _embed_with_ollama(
            docs,
            base_url=settings.ollama_base_url,
            model=settings.ollama_embed_model,
            timeout_s=15.0,
        )
        backend = f"ollama:{settings.ollama_embed_model}"
    except Exception as exc:
        logger.warning("Ollama embedding model unavailable (%s); using Chroma default embeddings.", type(exc).__name__)

    if force_reindex:
        try:
            client.delete_collection(COLLECTION_NAME)
        except Exception:
            pass

    try:
        collection = client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine", "embedding_backend": backend},
        )
        # Check if existing collection dimension/backend changed
        existing_backend = (collection.metadata or {}).get("embedding_backend")
        if collection.count() > 0 and existing_backend and existing_backend != backend:
            client.delete_collection(COLLECTION_NAME)
            collection = client.get_or_create_collection(
                name=COLLECTION_NAME,
                metadata={"hnsw:space": "cosine", "embedding_backend": backend},
            )

        if embeddings is not None:
            collection.upsert(ids=ids, documents=docs, metadatas=metadatas, embeddings=embeddings)
        else:
            collection.upsert(ids=ids, documents=docs, metadatas=metadatas)

        return {"status": "ok", "indexed": len(ids), "embedding_backend": backend}
    except Exception as exc:
        logger.warning("Chroma indexing failed (%s).", type(exc).__name__)
        return {"status": "error", "reason": type(exc).__name__, "indexed": 0}


def retrieve_runbook_sections(
    db: Session,
    failure_class: str,
    query_text: str,
    top_k: int = 3,
    min_similarity: Optional[float] = None,
    allow_unfiltered_for_qa: bool = False,
) -> tuple[list[dict], str]:
    """Retrieve up to top_k active runbook chunks from ChromaDB (with exact-class lookup fallback).

    Returns (sections, retrieval_source).
    """
    settings = get_settings()
    threshold = min_similarity if min_similarity is not None else settings.rag_min_similarity

    if not allow_unfiltered_for_qa and failure_class in ("healthy", "inconclusive", "unclassified"):
        return [], "none_required"

    # Attempt persistent ChromaDB retrieval first
    persist_dir = Path(settings.chroma_persist_dir)
    if persist_dir.exists():
        try:
            import chromadb  # type: ignore

            client = _make_client(persist_dir)
            collection = client.get_collection(COLLECTION_NAME)
            if collection.count() > 0:
                backend = str((collection.metadata or {}).get("embedding_backend", "chroma_default"))
                where_filter: Optional[dict] = None
                if not allow_unfiltered_for_qa and failure_class not in ("healthy", "inconclusive", "unclassified"):
                    where_filter = {
                        "$and": [
                            {"failure_class": failure_class},
                            {"version": RUNBOOK_ACTIVE_VERSION},
                            {"is_active": True},
                        ]
                    }

                query_kwargs: dict[str, Any] = {
                    "n_results": min(top_k, LIMITS["RAG_TOP_K"]),
                }
                if where_filter:
                    query_kwargs["where"] = where_filter

                if backend.startswith("ollama:"):
                    embed_model = backend.split(":", 1)[1]
                    q_vec = _embed_with_ollama([query_text], settings.ollama_base_url, embed_model, timeout_s=8.0)
                    query_kwargs["query_embeddings"] = q_vec
                else:
                    query_kwargs["query_texts"] = [query_text]

                res = collection.query(**query_kwargs)
                ids = (res.get("ids") or [[]])[0]
                distances = (res.get("distances") or [[]])[0]
                matched: list[dict] = []
                for gid, dist in zip(ids, distances):
                    similarity = round(max(0.0, 1.0 - float(dist)), 3)
                    if similarity < threshold:
                        continue
                    row = db.get(GuideChunk, gid)
                    if row and row.is_active and (allow_unfiltered_for_qa or row.failure_class == failure_class):
                        matched.append(
                            {
                                "guide_ref": row.guide_ref,
                                "runbook_id": row.runbook_id,
                                "version": row.version,
                                "section": row.section,
                                "heading": row.heading,
                                "text": row.text,
                                "similarity": similarity,
                                "embedding_backend": backend,
                            }
                        )
                if matched:
                    matched.sort(key=lambda r: (0 if r["section"] == "2" else 1, -r["similarity"]))
                    return matched[:top_k], "chroma"
        except Exception as exc:
            logger.debug("Chroma retrieval unavailable, falling back to exact-class lookup: %s", type(exc).__name__)

    # Exact-class lookup fallback against approved `guide_chunks` table
    if allow_unfiltered_for_qa and failure_class in ("healthy", "inconclusive", "unclassified"):
        return [], "none_required"

    rows = db.scalars(
        select(GuideChunk).where(
            GuideChunk.failure_class == failure_class,
            GuideChunk.version == RUNBOOK_ACTIVE_VERSION,
            GuideChunk.is_active.is_(True),
        )
    ).all()
    if not rows:
        return [], "no_guide_match"

    q_tokens = _tokenize(query_text)
    scored = []
    for row in rows:
        r_tokens = _tokenize(f"{row.heading} {row.text}")
        overlap = len(q_tokens & r_tokens) / max(1, len(q_tokens))
        scored.append((0 if row.section == "2" else 1, -overlap, row.section, row))
    scored.sort(key=lambda t: (t[0], t[1], t[2]))

    results = [
        {
            "guide_ref": row.guide_ref,
            "runbook_id": row.runbook_id,
            "version": row.version,
            "section": row.section,
            "heading": row.heading,
            "text": row.text,
            "similarity": round(0.5 + min(0.49, -neg_ov), 3),
            "embedding_backend": "sql_exact_class",
        }
        for _, neg_ov, _, row in scored[:top_k]
    ]
    return results, "exact_class_lookup"
