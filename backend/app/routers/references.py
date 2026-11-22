from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.db.engine import get_db
from app.ai import billing
from app.core.errors import error_body
from fastapi.responses import JSONResponse
from app.services.memory_retrieval import RetrievalError
from app.ai.memory_providers import MemoryProviderError
from app.services.reference_retrieval import search_references

router = APIRouter(prefix="/references", tags=["references"])


class ReferenceSearch(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    subject: str | None = None
    top_k: int = Field(default=3, ge=1, le=10, alias="topK")


@router.post("/search")
async def search(body: ReferenceSearch, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if not await billing.rate_limited(f"reference_search:{user.id}", 20):
        return JSONResponse(status_code=429, content=error_body("RATE_LIMITED", "reference search rate limited"))
    try:
        return await search_references(db, body.query, body.subject, body.top_k)
    except (ValueError, RetrievalError):
        raise HTTPException(422, "invalid_reference_query") from None
    except MemoryProviderError:
        raise HTTPException(503, "reference_search_unavailable") from None
