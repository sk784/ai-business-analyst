"""One read-only facade shared by HTTP tools and the agent. Never executes model code."""
from dataclasses import dataclass
from decimal import Decimal
from copy import deepcopy
from uuid import UUID, uuid5
from time import monotonic

from pydantic import ValidationError

from app.application.revisions import ServiceError, missing
from app.domain.serialize import to_jsonable
from app.retrieval.scope import MENTION
from app.retrieval.hybrid import PENALTY
from .contracts import ARGUMENTS

MAX_REFS=40
MAX_ROWS=20


@dataclass(frozen=True, slots=True)
class FactBlock:
    block_id: str
    template: str
    data: dict
    evidence_ids: tuple[str,...]
    incomplete: bool
    evidence_truncated: bool

    def json(self):
        return {"block_id":self.block_id,"template":self.template,"data":deepcopy(self.data),
                "evidence_ids":list(self.evidence_ids),"incomplete":self.incomplete,
                "evidence_truncated":self.evidence_truncated}


class ToolsFacade:
    def __init__(self, report, revision, retrieval, run_id: UUID, metrics=None):
        if report.revision_id!=revision.id or revision.state!="SEALED":
            raise ServiceError("REPORT_SCOPE_INVALID","Несогласованный контекст отчёта",409)
        result=report.result
        if (result["as_of"]!=report.as_of.isoformat() or result["rule_version"]!=report.rule_version
                or result["completeness_declared"]!=report.completeness or result["currency"]!="RUB"):
            raise ServiceError("REPORT_CONTEXT_INVALID","Несогласованный сохранённый отчёт",409)
        self.report=report
        self.revision=revision
        self.retrieval=retrieval
        self.run_id=run_id
        self.metrics=metrics
        self._counter=0
        self.result=result
        self._evidence={e.id:e for e in revision.source.evidence}
        self._invoices={i.invoice_id:i for i in revision.source.snapshot.invoices}
        self._payments={p.payment_id:p for p in revision.source.snapshot.payments}
        self._contracts={c.contract_id:c for c in revision.source.snapshot.contracts}
        self._suppliers={c.supplier_id for c in self._contracts.values()} | {i.supplier_id for i in self._invoices.values()} | {p.supplier_id for p in self._payments.values() if p.supplier_id}

    @classmethod
    async def from_report(cls, repository, retrieval, report_id, run_id, metrics=None):
        report=await repository.get_report(report_id)
        rev=await repository.get_revision(report.revision_id)
        return cls(report,rev,retrieval,run_id,metrics)

    @property
    def metadata(self):
        return {"report_id":str(self.report.id),"revision_id":str(self.revision.id),
                "as_of":self.report.as_of.isoformat(),"currency":"RUB",
                "rule_version":self.report.rule_version,"completeness_declared":self.report.completeness,
                "preliminary":self.result["preliminary"]}

    def _block(self,template,data,refs=(),incomplete=False):
        refs=tuple(sorted(set(refs)))
        if not set(refs)<=self._evidence.keys():
            raise ServiceError("EVIDENCE_SCOPE_INVALID","Источник отсутствует в ревизии",409)
        self._counter+=1
        return FactBlock(str(uuid5(self.run_id,f"fact:{self._counter}")),template,deepcopy(data),
                         refs[:MAX_REFS],incomplete or len(refs)>MAX_REFS,len(refs)>MAX_REFS)

    def _assert_supplier(self,supplier):
        if supplier is not None and supplier not in self._suppliers:
            raise ServiceError("SUPPLIER_NOT_FOUND","Поставщик отсутствует в реестре",404)

    def question_scope(self,question):
        """Resolve explicit IDs exactly before a local model can see/route the query."""
        scopes={"C":self._contracts,"I":self._invoices,"S":self._suppliers}
        chosen={}
        for mention in MENTION.findall(question):
            kind=mention[0].upper()
            matches=[x for x in scopes[kind] if x.casefold()==mention.casefold()]
            if len(matches)!=1:
                raise ServiceError("QUESTION_ID_NOT_FOUND","Указанный ID отсутствует или неоднозначен",404)
            if kind in chosen and chosen[kind]!=matches[0]:
                raise ServiceError("QUESTION_SCOPE_CONFLICT","Несогласованные идентификаторы вопроса",422)
            chosen[kind]=matches[0]
        iid,cid,sid=chosen.get("I"),chosen.get("C"),chosen.get("S")
        inv=self._invoices.get(iid)
        if inv:
            if cid and cid!=inv.contract_id or sid and sid!=inv.supplier_id:
                raise ServiceError("QUESTION_SCOPE_CONFLICT","Счёт, договор и поставщик не совпадают",422)
            cid,sid=inv.contract_id,inv.supplier_id
        if cid and sid and self._contracts[cid].supplier_id!=sid:
            raise ServiceError("QUESTION_SCOPE_CONFLICT","Договор и поставщик не совпадают",422)
        return iid,cid,sid

    def constrain_question(self,question,name,arguments):
        """The planner cannot route an explicit subject to a different same-report subject."""
        iid,cid,sid=self.question_scope(question)
        if not any((iid,cid,sid)):
            return arguments
        result=dict(arguments)
        def bind(key,value):
            if value is not None:
                if key in result and result[key] is not None and result[key]!=value:
                    raise ServiceError("TOOL_SCOPE_CONFLICT","Инструмент выбрал другую область",422)
                result[key]=value
        if name=="reconcile_invoice":
            bind("invoice_id",iid)
            candidate=self._invoices.get(result.get("invoice_id"))
            if candidate is not None and (cid and candidate.contract_id!=cid or sid and candidate.supplier_id!=sid):
                raise ServiceError("TOOL_SCOPE_CONFLICT","Инструмент выбрал другой счёт",422)
        elif name=="search_contract_terms":
            bind("contract_id",cid)
            bind("supplier_id",sid)
        elif name=="list_findings":
            bind("invoice_id",iid)
            bind("contract_id",cid)
            bind("supplier_id",sid)
        elif name=="get_overdue":
            if iid or cid:
                raise ServiceError("TOOL_SCOPE_CONFLICT","Используйте сверку конкретного счёта",422)
            bind("supplier_id",sid)
        elif name=="get_audit_summary":
            raise ServiceError("TOOL_SCOPE_CONFLICT","Общая сводка не отвечает на вопрос с конкретным ID",422)
        return result

    async def call(self,name,arguments):
        started=monotonic()
        failed=True
        try:
            blocks=await self._call(name,arguments)
            failed=False
            return blocks
        finally:
            if self.metrics is not None:
                self.metrics.record_tool(name,(monotonic()-started)*1000,failed)

    async def _call(self,name,arguments):
        schema=ARGUMENTS.get(name)
        if schema is None:
            raise ServiceError("TOOL_NOT_ALLOWED","Инструмент не разрешён",422)
        try:
            args=schema.model_validate(arguments)
        except ValidationError:
            raise ServiceError("INVALID_TOOL_ARGS","Некорректные аргументы инструмента",422) from None
        # Explicit allowlist dispatch (no getattr from untrusted name).
        if name=="get_audit_summary":
            return [self._block("summary",dict(self.result["summary"]))]
        if name=="reconcile_invoice":
            return self._invoice(args.invoice_id)
        if name=="get_overdue":
            return self._overdue(args.supplier_id,args.offset,args.limit)
        if name=="list_findings":
            return self._findings(args.type,args.supplier_id,args.offset,args.limit,args.invoice_id,args.contract_id)
        return await self._search(args)

    def _invoice(self,iid):
        row=next((r for r in self.result["invoices"] if r["invoice_id"]==iid),None)
        if row is None or iid not in self._invoices:
            raise ServiceError("INVOICE_NOT_FOUND","Счёт отсутствует в отчёте",404)
        source=self._invoices[iid]
        contract=self._contracts.get(source.contract_id)
        # Include excluded/ambiguous payments that reference this invoice in raw records.
        related=[p for p in self.result["payments"]
                 if p["linked_invoice_id"]==iid or
                    (p["payment_id"] in self._payments and self._payments[p["payment_id"]].invoice_id==iid)]
        # Distinguish confirmed contract evidence from a candidate document.
        term=to_jsonable(contract) if contract else None
        if term:
            term.pop("evidence_ids",None)
        page=related[:MAX_ROWS]
        # Flag only displayed operations of the requested invoice, based on
        # trusted report findings. Never expose the other invoice's subject IDs.
        page_ids={p["payment_id"] for p in page}
        suspected=sorted({subject for finding in self.result["findings"]
                          if finding["type"]=="SUSPECTED_DUPLICATE_PAYMENT"
                          for subject in finding["subjects"] if subject in page_ids})
        data={k:v for k,v in row.items() if k not in ("evidence_ids","linked_payment_ids")}
        data.update({"linked_payment_ids":row["linked_payment_ids"][:MAX_ROWS],
                     "linked_payment_count":len(row["linked_payment_ids"]),
                     "approved_on":source.approved_on.isoformat() if source.approved_on else None,
                     "invoice_date":source.invoice_date.isoformat(),
                     "contract_term":term,"related_payment_count":len(related),
                     "related_payments":[{k:v for k,v in p.items() if k!="evidence_ids"} |
                          {"payment_date":self._payments[p["payment_id"]].payment_date.isoformat()}
                          for p in page],"payments_truncated":len(page)<len(related),
                     "suspected_duplicate_payment_ids":suspected})
        refs=list(row["evidence_ids"])
        for p in page:
            refs.extend(p["evidence_ids"])
        return [self._block("invoice",data,refs,
                            incomplete=row["due_status"]=="UNKNOWN" or data["payments_truncated"])]

    def _overdue(self,supplier,offset,limit):
        self._assert_supplier(supplier)
        scoped=[r for r in self.result["invoices"] if r["scope_status"]=="IN_SCOPE" and
                (supplier is None or r["supplier_id"]==supplier)]
        overdue=[r for r in scoped if r["due_status"]=="OVERDUE"]
        unknown=[r for r in scoped if r["due_status"]=="UNKNOWN"]
        page=overdue[offset:offset+limit]
        def money(rows,key):
            return format(sum((Decimal(r[key]) for r in rows),Decimal("0")),".2f")
        data={"supplier_id":supplier,"total_overdue":money(overdue,"overdue_amount"),
              "overdue_count":len(overdue),"unknown_due_count":len(unknown),
              "unknown_due_outstanding":money(unknown,"outstanding_amount"),
              "offset":offset,"limit":limit,"next_offset":offset+len(page) if offset+len(page)<len(overdue) else None,
              "items":[{k:r[k] for k in ("invoice_id","supplier_id","overdue_amount","due_on","days_overdue")}
                       for r in page]}
        refs=[e for r in page for e in r["evidence_ids"]]
        return [self._block("overdue",data,refs,incomplete=bool(unknown) or len(page)<len(overdue))]

    def _findings(self,kind,supplier,offset,limit,invoice_id=None,contract_id=None):
        self._assert_supplier(supplier)
        if invoice_id is not None and invoice_id not in self._invoices:
            raise ServiceError("INVOICE_NOT_FOUND","Счёт отсутствует в отчёте",404)
        if contract_id is not None and contract_id not in self._contracts:
            raise ServiceError("CONTRACT_NOT_FOUND","Договор отсутствует в отчёте",404)
        if invoice_id and (contract_id and self._invoices[invoice_id].contract_id!=contract_id or
                           supplier and self._invoices[invoice_id].supplier_id!=supplier):
            raise ServiceError("TOOL_SCOPE_CONFLICT","Фильтры не совпадают",422)
        if contract_id and supplier and self._contracts[contract_id].supplier_id!=supplier:
            raise ServiceError("TOOL_SCOPE_CONFLICT","Фильтры не совпадают",422)
        def subject_matches(subject):
            inv=self._invoices.get(subject)
            pay=self._payments.get(subject)
            if inv is None and pay and pay.invoice_id:
                inv=self._invoices.get(pay.invoice_id)
            owner=pay.supplier_id if pay else inv.supplier_id if inv else None
            return (supplier is None or owner==supplier) and (
                    invoice_id is None or inv is not None and inv.invoice_id==invoice_id) and (
                    contract_id is None or inv is not None and inv.contract_id==contract_id)
        rows=[r for r in self.result["findings"] if (kind is None or r["type"]==kind) and
              (not (supplier or invoice_id or contract_id) or any(subject_matches(s) for s in r["subjects"]))]
        page=rows[offset:offset+limit]
        counts={}
        for r in rows:
            counts[r["type"]]=counts.get(r["type"],0)+1
        items=[]
        for r in page:
            # Subject list bounded. Underlying original finding is available in full report.
            items.append({k:v for k,v in r.items() if k not in ("evidence_ids","subjects")} |
                         {"subjects":r["subjects"][:MAX_ROWS],"subject_count":len(r["subjects"])})
        data={"type":kind,"supplier_id":supplier,"invoice_id":invoice_id,"contract_id":contract_id,"count":len(rows),"counts_by_type":counts,
              "offset":offset,"limit":limit,"next_offset":offset+len(page) if offset+len(page)<len(rows) else None,
              "items":items,"loss_total":None}
        refs=[e for r in page for e in r["evidence_ids"]]
        return [self._block("findings",data,refs,
                     incomplete=len(page)<len(rows) or any(i["subject_count"]>len(i["subjects"]) for i in items))]

    async def _search(self,args):
        result=await self.retrieval.search(self.revision,args.query,contract_id=args.contract_id,
                                           supplier_id=args.supplier_id,k=args.k,mode="lexical")
        penalty_question=bool(PENALTY.search(args.query))
        hits=[h for h in result["hits"] if not penalty_question or PENALTY.search(h["text"])]
        if result["status"]!="FOUND" or not hits:
            raise ServiceError("NO_CONTRACT_SOURCE","Подходящий источник не найден",404)
        blocks=[]
        # Only actual verified binding permits a typed term proposition.
        seen=set()
        for h in hits:
            cid=h["verified_contract_id"]
            ev=self._evidence.get(h["evidence_id"])
            if ev is None or not ev.text or ev.text[h["start"]:h["end"]]!=h["text"]:
                raise ServiceError("EVIDENCE_SCOPE_INVALID","Цитата не совпадает с источником",409)
            if cid and cid not in seen and not penalty_question:
                seen.add(cid)
                c=self._contracts[cid]
                quote=dict(self.revision.confirmations).get(cid)
                term=to_jsonable(c)
                refs=tuple(term.pop("evidence_ids"))
                if not quote or not any(quote in (self._evidence[e].text or "") for e in refs):
                    raise ServiceError("EVIDENCE_SCOPE_INVALID","Условие не подтверждено источником",409)
                blocks.append(self._block("contract_term",term|{"confirmed_quote":quote},refs,
                                                incomplete=c.term_status.value!="VERIFIED"))
            blocks.append(self._block("source_quote",{k:h[k] for k in
                ("file_name","page","text","chunk_id","document_id","document_binding","verified_contract_id",
                 "start","end","source_sha256","text_sha256")},(h["evidence_id"],),
                incomplete=penalty_question or h["document_binding"]!="VERIFIED"))
        return blocks
