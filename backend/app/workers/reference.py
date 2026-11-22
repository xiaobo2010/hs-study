from sqlalchemy import delete, false, select, update

from app.ai.memory_config import memory_settings
from app.ai.memory_providers import MemoryProviderClient
from app.db.engine import SessionLocal
from app.models.reference import ReferenceChunk, ReferenceDocument
from app.services.memory_chunking import chunk_memory
from app.workers import WorkerError, register
from app.workers.memory import _validate_vectors

_provider_client = MemoryProviderClient


def _matches(row, params, job_id):
    return (row is not None and row.status == "active" and row.review_status != "removed"
            and row.version == params.get("version") and row.content_hash == params.get("contentHash")
            and (row.meta or {}).get("index_job_id") == job_id)


async def _locked(db, document_id):
    if db.get_bind().dialect.name == "sqlite":
        await db.execute(update(ReferenceDocument).where(false()).values(id=ReferenceDocument.id))
    return await db.scalar(select(ReferenceDocument).where(ReferenceDocument.id == document_id).with_for_update())


async def _record_failure(params, job_id, code):
    async with SessionLocal() as db:
        row = await _locked(db, params["documentId"])
        if _matches(row, params, job_id):
            row.meta = {**(row.meta or {}), "index_status": "failed", "last_index_error": code}
            await db.commit()


@register("reference.index")
async def index_reference(db, job):
    params, job_id = dict(job.params or {}), job.id
    if not all(key in params for key in ("documentId", "contentHash", "version")):
        raise WorkerError("REFERENCE_JOB_INVALID", "missing reference snapshot")
    async with SessionLocal() as read_db:
        row = await read_db.get(ReferenceDocument, params["documentId"])
        if not _matches(row, params, job_id):
            return {"skipped": True, "reason": "stale_reference"}
        title, content, subject = row.title, row.content, row.subject
    settings = memory_settings()
    try:
        chunks = chunk_memory(kind="writing_material" if subject == "chinese" else "personal",
                              title=title, content=content, subject=subject)
        vectors = await _provider_client().embed_texts([chunk.embed_input for chunk in chunks])
        if _validate_vectors(vectors, len(chunks), settings.embedding_dim) is not None:
            raise WorkerError("REFERENCE_INVALID_EMBEDDINGS", "invalid embedding response")
        async with SessionLocal() as write_db:
            row = await _locked(write_db, params["documentId"])
            if not _matches(row, params, job_id):
                return {"skipped": True, "reason": "stale_reference"}
            await write_db.execute(delete(ReferenceChunk).where(ReferenceChunk.document_id == row.id))
            for chunk, vector in zip(chunks, vectors, strict=True):
                write_db.add(ReferenceChunk(
                    document_id=row.id, chunk_index=chunk.index, content=chunk.content,
                    content_hash=chunk.content_hash, embedding=vector, embedding_model=settings.embeddings_model,
                ))
            row.embedding_model = settings.embeddings_model
            row.meta = {**(row.meta or {}), "index_status": "ready", "last_index_error": None}
            await write_db.commit()
        return {"indexed": True, "documentId": params["documentId"], "chunks": len(chunks)}
    except Exception as exc:
        code = getattr(exc, "code", "REFERENCE_INDEX_FAILED")
        await _record_failure(params, job_id, code)
        raise WorkerError("REFERENCE_INDEX_FAILED", code) from None
