"""Page-local immutable chunks; offsets refer to the stored normalized page."""
from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID, uuid5

from app.application.revisions import Revision
from app.ingestion.models import Role

CHUNKER_VERSION = "page-window-v1"
MAX_CHARS = 1200
MIN_CUT = 800
OVERLAP = 160


@dataclass(frozen=True, slots=True)
class Chunk:
    id: UUID
    revision_id: UUID
    document_id: UUID
    evidence_id: UUID
    page: int
    ordinal: int
    start: int
    end: int
    text: str
    text_sha: str


def page_chunks(revision: UUID, document: UUID, evidence: UUID, page: int, text: str):
    cursor = 0
    ordinal = 0
    while cursor < len(text):
        end = min(cursor + MAX_CHARS, len(text))
        if end < len(text):
            boundary = text.rfind(" ", cursor + MIN_CUT, end)
            if boundary != -1:
                end = boundary
        next_end = end
        start = cursor
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if start < end:
            ordinal += 1
            fragment = text[start:end]
            digest = sha256(fragment.encode()).hexdigest()
            cid = uuid5(evidence, f"{CHUNKER_VERSION}:{ordinal}:{start}:{end}:{digest}")
            yield Chunk(cid, revision, document, evidence, page, ordinal, start, end, fragment, digest)
        if next_end >= len(text):
            break
        # Advance even for whitespace-only windows; overlap never crosses a page.
        cursor = max(cursor + 1, next_end - OVERLAP) if start < end else next_end


def chunks_for(revision: Revision, documents: set[UUID]) -> tuple[Chunk, ...]:
    eligible = {d.id for d in revision.source.documents
                if d.role == Role.CONTRACT and d.id in documents}
    result = []
    for e in sorted(revision.source.evidence, key=lambda e: (str(e.document_id), e.page or 0)):
        if e.kind == "PDF" and e.document_id in eligible and e.text:
            result.extend(page_chunks(revision.id, e.document_id, UUID(e.id), e.page, e.text))
    return tuple(result)
