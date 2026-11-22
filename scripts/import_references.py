import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select
from app.db.engine import SessionLocal
from app.ai.memory_config import memory_settings
from app.ai.memory_providers import MemoryProviderClient
from app.models.reference import ReferenceChunk, ReferenceDocument
from app.services.memory_chunking import chunk_memory


async def run(args):
    model = memory_settings().embeddings_model
    if model != "BAAI/bge-m3":
        raise RuntimeError("Unexpected embedding model; refusing bulk import")
    client = MemoryProviderClient()
    stats = {"created": 0, "existing": 0, "indexed": 0, "chunks": 0, "failed": 0}
    rows = [json.loads(line) for line in Path(args.input).read_text().splitlines() if line.strip()]
    for source in rows:
        content_hash = hashlib.sha256(source["content"].encode()).hexdigest()
        async with SessionLocal() as db:
            document = await db.scalar(select(ReferenceDocument).where(ReferenceDocument.source_key == source["source_key"]))
            if document:
                if document.content_hash != content_hash:
                    raise RuntimeError("Source key collision with different content")
                stats["existing"] += 1
                if document.status != "active" or document.review_status == "removed" or document.embedding_model == model:
                    continue
            else:
                document = ReferenceDocument(
                    source_key=source["source_key"], batch_id=source.get("batch_id", "import"),
                    subject=source["subject"], title=source["title"], source_url=source.get("source_url") or "",
                    content=source["content"], content_hash=content_hash, status="active", review_status="pending",
                    meta={**(source.get("meta") or {}), "review_status": "pending"},
                )
                db.add(document)
                await db.commit()
                await db.refresh(document)
                stats["created"] += 1
            document_id = document.id
            content = document.content
            title = document.title
            subject = document.subject
            version = document.version
        if args.no_embeddings:
            continue
        chunks = chunk_memory(kind="writing_material" if subject == "chinese" else "personal",
                              title=title, content=content, subject=subject)
        try:
            vectors = await client.embed_texts([chunk.embed_input for chunk in chunks])
            async with SessionLocal() as db:
                document = await db.get(ReferenceDocument, document_id)
                if document is None or document.version != version or document.content_hash != content_hash or document.status != "active":
                    raise RuntimeError("Reference changed during indexing; retry import")
                existing = (await db.scalars(select(ReferenceChunk).where(ReferenceChunk.document_id == document_id))).all()
                if existing:
                    raise RuntimeError("Unexpected partial index; review before retry")
                for chunk, vector in zip(chunks, vectors, strict=True):
                    db.add(ReferenceChunk(document_id=document_id, chunk_index=chunk.index,
                                          content=chunk.content, content_hash=chunk.content_hash,
                                          embedding=vector, embedding_model=model))
                document.embedding_model = model
                await db.commit()
            stats["indexed"] += 1
            stats["chunks"] += len(chunks)
        except Exception as exc:
            stats["failed"] += 1
            print(json.dumps({"document_id": document_id, "error_type": type(exc).__name__,
                              "code": getattr(exc, "code", "IMPORT_ERROR")}), flush=True)
            if stats["failed"] >= 3:
                raise RuntimeError("Bulk indexing stopped after three errors") from None
        if (stats["created"] + stats["existing"]) % 10 == 0:
            print(json.dumps(stats), flush=True)
    print(json.dumps({"final": stats}), flush=True)
    if stats["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--no-embeddings", action="store_true")
    asyncio.run(run(parser.parse_args()))
