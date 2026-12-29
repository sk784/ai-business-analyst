"""Read-only retrieval endpoints; indexing only writes derived vectors."""
import asyncio
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import Field, StrictInt

from app.api.revisions import StrictBody
from app.application.revisions import ServiceError
from app.domain.models import ID_PATTERN

router=APIRouter(prefix="/api/v1")


class SearchBody(StrictBody):
    query: str = Field(min_length=1,max_length=500)
    contract_id: str | None = Field(default=None,max_length=64)
    supplier_id: str | None = Field(default=None,max_length=64)
    document_id: UUID | None = None
    k: StrictInt = Field(default=5,ge=1,le=5)
    mode: Literal["lexical","semantic","hybrid"] = "lexical"


@router.post("/revisions/{revision_id}/retrieval/search")
async def search(revision_id: UUID, body: SearchBody, request: Request):
    for value in (body.contract_id,body.supplier_id):
        if value is not None and not ID_PATTERN.fullmatch(value):
            raise ServiceError("INVALID_ID","Некорректный идентификатор",422)
    rev=await request.app.state.repository.get_revision(revision_id)
    return await request.app.state.retrieval.search(rev,**body.model_dump())


@router.post("/revisions/{revision_id}/retrieval/index/{document_id}")
async def index(revision_id: UUID,document_id: UUID,request: Request):
    rev=await request.app.state.repository.get_revision(revision_id)
    try:
        async with asyncio.timeout(300):
            return await request.app.state.retrieval.index_document(rev,document_id)
    except asyncio.TimeoutError:
        raise ServiceError("INDEX_TIMEOUT", "Истекло время индексации", 503) from None


@router.post("/revisions/{revision_id}/contracts/{contract_id}/propose")
async def propose_unavailable(revision_id: UUID,contract_id: str,request: Request):
    """No pretend language model extraction: this stage only implements retrieval."""
    rev=await request.app.state.repository.get_revision(revision_id)
    if not any(c.contract_id==contract_id for c in rev.source.snapshot.contracts):
        raise ServiceError("NOT_FOUND","Объект не найден",404)
    raise ServiceError("AI_UNAVAILABLE","Генерация предложения не подключена. Используйте ручную проверку и поиск.",503)
