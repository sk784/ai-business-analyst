"""Day 3 routes: upload, source evidence, manual confirmation, seal, report."""
import asyncio
from datetime import date
from uuid import UUID, uuid4
from urllib.parse import quote as urlquote

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from starlette.datastructures import UploadFile

from app.application.revisions import (
    Confirmation, Report, ServiceError, confirm, conflict, missing, seal,
)
from app.domain.models import IdentityStatus, TermType
from app.domain.reconcile import RULE_VERSION, reconcile
from app.domain.serialize import to_jsonable
from app.ingestion.models import FileInput, ImportIssue, Role
from app.ingestion.parser import MAX_FILE, MAX_TOTAL, MAX_PDFS, calendar_date, prepare_import

router = APIRouter(prefix="/api/v1")
MAX_HTTP = MAX_TOTAL + 256 * 1024  # multipart overhead, independently cap sum of files


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DatasetBody(StrictBody):
    name: str = Field(min_length=1, max_length=120)


class ConfirmationBody(StrictBody):
    expected_version: StrictInt = Field(ge=1)
    identity_status: IdentityStatus
    term_type: TermType
    source_doc_id: UUID | None = None
    evidence_id: str | None = Field(default=None, max_length=64)
    quote: str | None = Field(default=None, max_length=2000)
    calendar_days: StrictInt | None = Field(default=None, ge=0, le=365)
    fixed_due_date: str | None = Field(default=None, pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class SealBody(StrictBody):
    expected_version: StrictInt = Field(ge=1)


class ReportBody(StrictBody):
    as_of: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    completeness_declared: StrictBool


class BodyLimit:
    """Limit request bytes before multipart parsing, including streaming uploads."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope.get("method") not in {"POST", "PUT", "PATCH"}:
            return await self.app(scope, receive, send)
        # Import body cap, other JSON mutations are small.
        limit = MAX_HTTP if scope.get("path","").endswith("/revisions") else 64 * 1024
        lengths = [v for k,v in scope.get("headers", []) if k == b"content-length"]
        if lengths:
            try:
                if len(lengths) != 1 or int(lengths[0]) < 0:
                    raise ValueError
                if int(lengths[0]) > limit:
                    return await self._reject(send)
            except ValueError:
                return await self._reject(send, 400)
        total = 0

        async def bounded():
            nonlocal total
            msg = await receive()
            if msg["type"] == "http.request":
                total += len(msg.get("body", b""))
                if total > limit:
                    raise HTTPException(413, "Превышен размер запроса")
            return msg
        return await self.app(scope, bounded, send)

    @staticmethod
    async def _reject(send, status=413):
        import json
        body = json.dumps({"error": {"code":"BODY_LIMIT","message":"Недопустимый размер запроса",
                                    "details":[]}},ensure_ascii=False).encode()
        await send({"type":"http.response.start","status":status,
                    "headers":[(b"content-type",b"application/json"),(b"content-length",str(len(body)).encode())]})
        await send({"type":"http.response.body","body":body})


def doc_json(doc):
    return {"id":str(doc.id),"role":doc.role.value,"name":doc.name,"sha256":doc.sha256,
            "mime":doc.mime,"byte_size":len(doc.content),"parse_state":doc.parse_state,
            "contract_hint":doc.contract_hint}


def revision_json(r):
    s = r.source
    return {
        "id":str(r.id),"dataset_id":str(r.dataset_id),"revision_number":r.number,
        "version":r.version,"state":r.state,"input_hash":s.fingerprint,
        "warnings":list(s.warnings),"documents":[doc_json(d) for d in s.documents],
        "counts":{"invoice_rows":len(s.snapshot.invoices),
                  "invoice_unique":len({i.invoice_id for i in s.snapshot.invoices}),
                  "payment_rows":len(s.snapshot.payments),
                  "payment_unique":len({p.payment_id for p in s.snapshot.payments}),
                  "contracts":len(s.snapshot.contracts),
                  "confirmed_identities":sum(c.identity_status==IdentityStatus.VERIFIED for c in s.snapshot.contracts),
                  "evidence":len(s.evidence)},
    }


def report_json(report, full=True):
    meta = {"id":str(report.id),"revision_id":str(report.revision_id),"as_of":report.as_of.isoformat(),
            "completeness_declared":report.completeness,"rule_version":report.rule_version,"state":"READY"}
    if full:
        meta["result"] = report.result
    else:
        meta["summary"] = report.result["summary"]
    return meta


def repo(request):
    return request.app.state.repository


async def worker(request, fn, *args):
    # Keep the slot occupied until underlying work finishes, including on cancel.
    import anyio
    async with request.app.state.parse_slots:
        return await anyio.to_thread.run_sync(fn, *args, abandon_on_cancel=False)


def api_date(value):
    try:
        return calendar_date(value)
    except (ValueError, TypeError):
        raise ServiceError("DATE_INVALID", "Некорректная календарная дата", 422) from None


@router.post("/datasets",status_code=201)
async def create_dataset(body: DatasetBody, request: Request):
    name = body.name.strip()
    if not name or "\x00" in name:
        raise ServiceError("NAME_INVALID","Требуется название набора",422)
    d = await repo(request).create_dataset(name)
    return {"id":str(d.id),"name":d.name}


@router.get("/datasets/{dataset_id}/revisions")
async def revisions(dataset_id: UUID, request: Request):
    return {"items":[revision_json(r) for r in await repo(request).list_revisions(dataset_id)]}


@router.post("/datasets/{dataset_id}/revisions",status_code=201,
    openapi_extra={"requestBody":{"required":True,"content":{"multipart/form-data":{"schema":{
        "type":"object","required":["invoices_file","payments_file"],"properties":{
            "invoices_file":{"type":"string","format":"binary"},
            "payments_file":{"type":"string","format":"binary"},
            "contracts":{"type":"array","items":{"type":"string","format":"binary"}},
            "force_new_draft":{"type":"boolean","default":False}}}}}}})
async def upload(dataset_id: UUID, request: Request, response: Response,
                 idempotency_key: str | None = Header(default=None, max_length=120)):
    if not request.headers.get("content-type","").lower().startswith("multipart/form-data;"):
        raise ImportIssue("MULTIPART_REQUIRED","Требуется multipart/form-data",status=415)
    if idempotency_key is not None and not idempotency_key.strip():
        raise ServiceError("IDEMPOTENCY_KEY_INVALID","Пустой Idempotency-Key",422)
    # Do not accept ambiguous repeated register fields.
    async with request.form(max_files=MAX_PDFS + 2,max_fields=2,max_part_size=8192) as form:
        allowed = {"invoices_file","payments_file","contracts","force_new_draft"}
        if set(form.keys()) - allowed:
            raise ImportIssue("FIELDS","Неизвестные поля загрузки")
        invs, pays, contracts, forces = (form.getlist(k) for k in
                    ("invoices_file","payments_file","contracts","force_new_draft"))
        if len(invs)!=1 or len(pays)!=1 or len(forces)>1:
            raise ImportIssue("FIELDS","Требуется один реестр каждого типа")
        force_value = forces[0] if forces else "false"
        if force_value not in ("true","false"):
            raise ImportIssue("FORCE_VALUE","force_new_draft должен быть true или false")
        force = force_value == "true"
        if force and not idempotency_key:
            raise ServiceError("IDEMPOTENCY_KEY_REQUIRED","Для новой копии нужен Idempotency-Key",422)
        total = 0
        files = []
        for item in [*invs,*pays,*contracts]:
            if not isinstance(item,UploadFile) or not item.filename:
                raise ImportIssue("FILE_REQUIRED","Требуется файл")
            b = await item.read(MAX_FILE + 1)
            total += len(b)
            if len(b)>MAX_FILE or total>MAX_TOTAL:
                raise ImportIssue("IMPORT_SIZE","Превышен лимит файлов",status=413)
            files.append(FileInput(item.filename,b))
        source = await worker(request,prepare_import,uuid4(),files[0],files[1],tuple(files[2:]))
    r,created = await repo(request).import_revision(dataset_id,source,force,idempotency_key)
    response.status_code = 201 if created else 200
    return revision_json(r)


@router.get("/revisions/{revision_id}")
async def get_revision(revision_id: UUID, request: Request):
    return revision_json(await repo(request).get_revision(revision_id))


@router.get("/revisions/{revision_id}/contracts")
async def get_contracts(revision_id: UUID, request: Request):
    r = await repo(request).get_revision(revision_id)
    quotes = dict(r.confirmations)
    docs_by_evidence = {e.id: str(e.document_id) for e in r.source.evidence}
    items=[]
    for c in r.source.snapshot.contracts:
        row=to_jsonable(c)
        row["quote"]=quotes.get(c.contract_id)
        row["source_doc_id"]=docs_by_evidence.get(c.evidence_ids[0]) if c.evidence_ids else None
        row["candidate_document_ids"]=[str(d.id) for d in r.source.documents
                                        if d.role==Role.CONTRACT and d.contract_hint==c.contract_id]
        items.append(row)
    return {"version":r.version,"state":r.state,"items":items}


@router.get("/revisions/{revision_id}/documents/{document_id}/evidence")
async def document_evidence(revision_id: UUID, document_id: UUID, request: Request):
    r=await repo(request).get_revision(revision_id)
    if not any(d.id==document_id for d in r.source.documents):
        raise missing()
    # Metadata only, contents by individual scoped evidence endpoint.
    return {"items":[{"id":e.id,"kind":e.kind,"page":e.page,"sheet":e.sheet,
                       "row":e.row,"record":e.record}
                      for e in r.source.evidence if e.document_id==document_id]}


@router.get("/revisions/{revision_id}/evidence/{evidence_id}")
async def get_evidence(revision_id: UUID,evidence_id: UUID,request: Request):
    r=await repo(request).get_revision(revision_id)
    ev=next((e for e in r.source.evidence if e.id==str(evidence_id)),None)
    if ev is None:
        raise missing()
    doc=next(d for d in r.source.documents if d.id==ev.document_id)
    return {"id":ev.id,"revision_id":str(revision_id),"document":doc_json(doc),"kind":ev.kind,
            "page":ev.page,"sheet":ev.sheet,"record":ev.record,"row":ev.row,
            "text":ev.text,"values":dict(ev.values)}


@router.get("/revisions/{revision_id}/documents/{document_id}/download")
async def download_document(revision_id: UUID,document_id: UUID,request: Request):
    r=await repo(request).get_revision(revision_id)
    doc=next((d for d in r.source.documents if d.id==document_id),None)
    if doc is None:
        raise missing()
    return Response(doc.content,media_type="application/octet-stream",headers={
        "Content-Disposition":f"attachment; filename*=UTF-8''{urlquote(doc.name,safe='')}",
        "X-Content-Type-Options":"nosniff"})


@router.put("/revisions/{revision_id}/contracts/{contract_id}/confirmation")
async def confirm_contract(revision_id: UUID,contract_id: str,body: ConfirmationBody,request: Request):
    cmd=Confirmation(body.expected_version,body.identity_status,body.term_type,body.source_doc_id,
                     body.evidence_id,body.quote,body.calendar_days,
                     api_date(body.fixed_due_date) if body.fixed_due_date else None)
    r=await repo(request).change_revision(revision_id,lambda current:confirm(current,contract_id,cmd))
    return revision_json(r)


@router.post("/revisions/{revision_id}/seal")
async def seal_revision(revision_id: UUID,body: SealBody,request: Request):
    r=await repo(request).change_revision(revision_id,lambda current:seal(current,body.expected_version))
    return revision_json(r)


@router.post("/revisions/{revision_id}/reports",status_code=201)
async def create_report(revision_id: UUID,body: ReportBody,request: Request,response: Response):
    r=await repo(request).get_revision(revision_id)
    if r.state!="SEALED":
        raise conflict("Сначала закройте ревизию")
    as_of=api_date(body.as_of)
    result=await worker(request,reconcile,r.source.snapshot,as_of,body.completeness_declared,RULE_VERSION)
    report=Report(uuid4(),r.id,as_of,body.completeness_declared,RULE_VERSION,to_jsonable(result))
    saved,created=await repo(request).save_report(report)
    response.status_code=201 if created else 200
    return report_json(saved)


@router.get("/reports/{report_id}")
async def get_report(report_id: UUID,request: Request):
    return report_json(await repo(request).get_report(report_id))


@router.get("/revisions/{revision_id}/reports")
async def list_reports(revision_id: UUID,request: Request):
    return {"items":[report_json(r,False) for r in await repo(request).list_reports(revision_id)]}
