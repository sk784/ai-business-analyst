"""PostgreSQL storage adapter. All mutations use explicit transactions and row locks."""
from contextlib import asynccontextmanager
import json
from uuid import UUID, uuid4

from app.application.revisions import (
    Dataset, Report, Revision, ServiceError, conflict, missing, new_revision,
)
from app.domain.models import (
    ApprovalStatus, Contract, IdentityStatus, Invoice, Payment, Snapshot, TermStatus, TermType,
)
from app.ingestion.models import Evidence, PreparedImport, Role, SourceDocument


def decoded(value):
    return json.loads(value) if isinstance(value, str) else value


class PostgresRepository:
    mode = "postgresql"

    def __init__(self, settings):
        self.settings = settings

    @asynccontextmanager
    async def connection(self):
        c = None
        try:
            import asyncpg
            s = self.settings
            c = await asyncpg.connect(host=s.postgres_host, port=s.postgres_port,
                                      user=s.postgres_user, password=s.postgres_password,
                                      database=s.postgres_db, timeout=3, command_timeout=30)
            yield c
        except ServiceError:
            raise
        except Exception:
            raise ServiceError("DATABASE_UNAVAILABLE", "База данных недоступна или операция не выполнена", 503) from None
        finally:
            if c is not None:
                try:
                    await c.close(timeout=3)
                except Exception:
                    c.terminate()

    async def create_dataset(self, name):
        d = Dataset(uuid4(), name)
        async with self.connection() as c:
            await c.execute("INSERT INTO datasets(id,name) VALUES($1,$2)", d.id, d.name)
        return d

    async def _load(self, c, rid):
        row = await c.fetchrow("SELECT * FROM dataset_revisions WHERE id=$1", rid)
        if row is None:
            raise missing()
        docs = tuple(SourceDocument(x["id"], Role(x["role"]), x["name"], x["sha256"], x["mime"],
                                    x["content"], x["parse_state"], x["contract_hint"])
                     for x in await c.fetch("SELECT * FROM source_documents WHERE revision_id=$1 ORDER BY role,name,id", rid))
        evidence = tuple(Evidence(str(x["id"]), x["document_id"], x["kind"], x["page"],
                                  x["sheet"], x["record"], x["physical_row"], x["text"],
                                  tuple(tuple(v) for v in decoded(x["values_json"])))
                         for x in await c.fetch("SELECT * FROM evidence_refs WHERE revision_id=$1 ORDER BY document_id,page,physical_row,id", rid))
        terms = await c.fetch("SELECT * FROM contracts WHERE revision_id=$1 ORDER BY contract_id", rid)
        contracts = tuple(Contract(x["contract_id"], x["supplier_id"], IdentityStatus(x["identity_status"]),
                                   TermType(x["term_type"]), TermStatus(x["term_status"]), x["calendar_days"],
                                   x["fixed_due_date"], x["trigger"],
                                   (str(x["evidence_id"]),) if x["evidence_id"] else ())
                          for x in terms)
        quotes = tuple((x["contract_id"], x["quote"]) for x in terms if x["quote"] is not None)
        invoices = tuple(Invoice(x["invoice_id"], x["supplier_id"], x["supplier_name"], x["contract_id"],
                                 x["invoice_date"], ApprovalStatus(x["approval_status"]), x["approved_on"],
                                 x["amount"], x["currency"], (str(x["evidence_id"]),))
                         for x in await c.fetch("SELECT * FROM invoice_rows WHERE revision_id=$1 ORDER BY invoice_id,evidence_id", rid))
        payments = tuple(Payment(x["payment_id"], x["supplier_id"], x["invoice_id"], x["payment_date"],
                                 x["amount"], x["currency"], x["purpose"], (str(x["evidence_id"]),))
                         for x in await c.fetch("SELECT * FROM payment_rows WHERE revision_id=$1 ORDER BY payment_id,evidence_id", rid))
        source = PreparedImport(rid, row["input_hash"], Snapshot(invoices, payments, contracts),
                                docs, evidence, tuple(decoded(row["warnings"])))
        return Revision(row["dataset_id"], row["rev_no"], row["version"], row["state"], source, quotes)

    async def list_revisions(self, dataset_id):
        async with self.connection() as c:
            async with c.transaction(isolation="repeatable_read", readonly=True):
                if not await c.fetchval("SELECT EXISTS(SELECT 1 FROM datasets WHERE id=$1)", dataset_id):
                    raise missing()
                rows = await c.fetch("SELECT id FROM dataset_revisions WHERE dataset_id=$1 ORDER BY rev_no", dataset_id)
                return [await self._load(c, r["id"]) for r in rows]

    async def get_revision(self, revision_id):
        async with self.connection() as c:
            async with c.transaction(isolation="repeatable_read", readonly=True):
                return await self._load(c, revision_id)

    async def _insert(self, c, r):
        s = r.source
        await c.execute("""INSERT INTO dataset_revisions(id,dataset_id,rev_no,version,state,input_hash,warnings)
                           VALUES($1,$2,$3,$4,$5,$6,$7::jsonb)""",
                        r.id, r.dataset_id, r.number, r.version, r.state, s.fingerprint, json.dumps(s.warnings))
        await c.executemany("""INSERT INTO source_documents(revision_id,id,role,name,sha256,mime,content,parse_state,contract_hint)
                               VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)""",
                            [(r.id,d.id,d.role.value,d.name,d.sha256,d.mime,d.content,d.parse_state,d.contract_hint) for d in s.documents])
        await c.executemany("""INSERT INTO evidence_refs(revision_id,id,document_id,kind,page,sheet,record,physical_row,text,values_json)
                               VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10::jsonb)""",
                            [(r.id,UUID(e.id),e.document_id,e.kind,e.page,e.sheet,e.record,e.row,e.text,json.dumps(e.values)) for e in s.evidence])
        await c.executemany("""INSERT INTO contracts(revision_id,contract_id,supplier_id,identity_status,term_type,term_status,
                               calendar_days,fixed_due_date,trigger,evidence_id,quote) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)""",
                            [(r.id,t.contract_id,t.supplier_id,t.identity_status.value,t.term_type.value,t.term_status.value,
                              t.calendar_days,t.fixed_due_date,t.trigger,None,None) for t in s.snapshot.contracts])
        await c.executemany("""INSERT INTO invoice_rows(revision_id,evidence_id,invoice_id,supplier_id,supplier_name,contract_id,
                               invoice_date,approval_status,approved_on,amount,currency) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)""",
                            [(r.id,UUID(i.evidence_ids[0]),i.invoice_id,i.supplier_id,i.supplier_name,i.contract_id,
                              i.invoice_date,i.approval_status.value,i.approved_on,i.amount,i.currency) for i in s.snapshot.invoices])
        await c.executemany("""INSERT INTO payment_rows(revision_id,evidence_id,payment_id,supplier_id,invoice_id,payment_date,
                               amount,currency,purpose) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)""",
                            [(r.id,UUID(p.evidence_ids[0]),p.payment_id,p.supplier_id,p.invoice_id,p.payment_date,
                              p.amount,p.currency,p.purpose) for p in s.snapshot.payments])

    async def import_revision(self, dataset_id, source, force, key):
        async with self.connection() as c:
            async with c.transaction():
                if not await c.fetchval("SELECT id FROM datasets WHERE id=$1 FOR UPDATE", dataset_id):
                    raise missing()
                if key:
                    op = await c.fetchrow("SELECT * FROM import_operations WHERE dataset_id=$1 AND key=$2", dataset_id, key)
                    if op:
                        if (op["fingerprint"], op["force_new"]) != (source.fingerprint, force):
                            raise conflict("Idempotency-Key уже связан с другим импортом")
                        await c.fetchval("SELECT id FROM dataset_revisions WHERE id=$1 FOR SHARE", op["revision_id"])
                        return await self._load(c, op["revision_id"]), False
                match = None if force else await c.fetchval(
                    "SELECT id FROM dataset_revisions WHERE dataset_id=$1 AND input_hash=$2 ORDER BY rev_no LIMIT 1",
                    dataset_id, source.fingerprint)
                if match:
                    await c.fetchval("SELECT id FROM dataset_revisions WHERE id=$1 FOR SHARE", match)
                    r, created = await self._load(c, match), False
                else:
                    number = await c.fetchval("SELECT coalesce(max(rev_no),0)+1 FROM dataset_revisions WHERE dataset_id=$1", dataset_id)
                    r, created = new_revision(dataset_id, number, source), True
                    await self._insert(c, r)
                if key:
                    await c.execute("""INSERT INTO import_operations(dataset_id,key,fingerprint,force_new,revision_id)
                                       VALUES($1,$2,$3,$4,$5)""",dataset_id,key,source.fingerprint,force,r.id)
                return r, created

    async def change_revision(self, revision_id, change):
        async with self.connection() as c:
            async with c.transaction():
                if not await c.fetchval("SELECT id FROM dataset_revisions WHERE id=$1 FOR UPDATE", revision_id):
                    raise missing()
                r = change(await self._load(c, revision_id))
                quotes = dict(r.confirmations)
                await c.execute("UPDATE dataset_revisions SET state=$2,version=$3 WHERE id=$1", r.id,r.state,r.version)
                await c.executemany("""UPDATE contracts SET identity_status=$3,term_type=$4,term_status=$5,calendar_days=$6,
                                      fixed_due_date=$7,trigger=$8,evidence_id=$9,quote=$10
                                      WHERE revision_id=$1 AND contract_id=$2""",
                                    [(r.id,t.contract_id,t.identity_status.value,t.term_type.value,t.term_status.value,
                                      t.calendar_days,t.fixed_due_date,t.trigger,UUID(t.evidence_ids[0]) if t.evidence_ids else None,
                                      quotes.get(t.contract_id)) for t in r.source.snapshot.contracts])
                return r

    @staticmethod
    def _report(row):
        return Report(row["id"], row["revision_id"], row["as_of"],row["completeness"],
                      row["rule_version"], decoded(row["result"]))

    async def save_report(self, report):
        async with self.connection() as c:
            async with c.transaction():
                # Revision is immutable after seal. Unique key handles concurrent identical reports.
                state = await c.fetchval("SELECT state FROM dataset_revisions WHERE id=$1 FOR UPDATE",report.revision_id)
                if state is None:
                    raise missing()
                if state != "SEALED":
                    raise conflict("Сначала закройте ревизию")
                row = await c.fetchrow("""INSERT INTO analysis_runs(id,revision_id,as_of,completeness,rule_version,result)
                    VALUES($1,$2,$3,$4,$5,$6::jsonb) ON CONFLICT(revision_id,as_of,completeness,rule_version)
                    DO NOTHING RETURNING *""",report.id,report.revision_id,report.as_of,report.completeness,
                    report.rule_version,json.dumps(report.result,ensure_ascii=False))
                if row:
                    return self._report(row), True
                row = await c.fetchrow("""SELECT * FROM analysis_runs WHERE revision_id=$1 AND as_of=$2
                                         AND completeness=$3 AND rule_version=$4""",
                                      report.revision_id,report.as_of,report.completeness,report.rule_version)
                return self._report(row), False

    async def get_report(self, report_id):
        async with self.connection() as c:
            row = await c.fetchrow("SELECT * FROM analysis_runs WHERE id=$1", report_id)
            if row is None:
                raise missing()
            return self._report(row)

    async def list_reports(self, revision_id):
        async with self.connection() as c:
            if not await c.fetchval("SELECT EXISTS(SELECT 1 FROM dataset_revisions WHERE id=$1)",revision_id):
                raise missing()
            return [self._report(x) for x in await c.fetch("SELECT * FROM analysis_runs WHERE revision_id=$1 ORDER BY created_at,id",revision_id)]
