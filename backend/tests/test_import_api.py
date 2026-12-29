"""End-to-end stage 07 tests. Golden terms are explicit test-only user input."""
from datetime import date
from dataclasses import replace
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
from uuid import uuid4
import asyncio
import json
import unittest

from app.application.revisions import Confirmation, confirm, new_revision, seal
from app.domain.models import IdentityStatus, TermType
from app.domain.reconcile import reconcile
from app.domain.serialize import to_jsonable
from app.ingestion.models import FileInput, ImportIssue
from app.ingestion.parser import prepare_import
from tests.fixture_loader import PUBLIC
from tests.test_http import client

TERMS = json.loads((PUBLIC / "golden/expected_contract_terms.json").read_text())
GOLD = json.loads((PUBLIC / "golden/expected_audit.json").read_text())
CUTOFF = date(2026, 12, 28)


def read_file(relative):
    p = PUBLIC / relative
    return FileInput(p.name, p.read_bytes())


def inputs(ext="csv", pay=None, inv=None, injection=False, pdfs=True):
    return (read_file(inv or f"inputs/invoices.{ext}"),
            read_file(pay or f"inputs/payments.{ext}"),
            tuple(read_file("negative/contract_injection/C-002.pdf" if injection and n == 2
                            else f"inputs/contracts/C-00{n}.pdf") for n in range(1,5)) if pdfs else ())


def confirmed(source):
    r = new_revision(uuid4(),1,source)
    for t in TERMS:
        d = next(x for x in source.documents if x.contract_hint == t["contract_id"])
        e = next(x for x in source.evidence if x.document_id == d.id and x.page == t["source"]["page"])
        r = confirm(r,t["contract_id"], Confirmation(r.version,IdentityStatus(t["identity_status"]),
            TermType(t["term_type"]),d.id,e.id,t["source"]["quote"],t["calendar_days"],
            date.fromisoformat(t["fixed_due_date"]) if t["fixed_due_date"] else None))
    return seal(r,r.version)


def assert_golden(test, result):
    test.assertEqual(result["summary"], GOLD["summary"])
    test.assertEqual(result["as_of"], GOLD["as_of"])
    by_id = {i["invoice_id"]:i for i in result["invoices"]}
    for expected in GOLD["invoices"]:
        r = dict(by_id[expected["invoice_id"]])
        r["excess_amount"] = r["overpaid_amount"]
        if r["scope_status"] != "IN_SCOPE":
            r["payment_status"] = r["scope_status"]
        test.assertEqual({k:r[k] for k in expected},expected)
    actual = {(f["type"],tuple(f["subjects"])):f["amount"] for f in result["findings"]}
    expected = {(f["type"],tuple(f["subjects"])):f["amount"] for f in GOLD["findings"]}
    test.assertEqual(actual,expected)


class ParserTests(unittest.TestCase):
    def test_csv_and_xlsx_golden_with_manual_confirmation(self):
        for ext in ("csv","xlsx"):
            with self.subTest(ext=ext):
                source = prepare_import(uuid4(),*inputs(ext))
                self.assertEqual((len(source.documents),len(source.evidence)),(6,27))
                self.assertTrue(all(c.identity_status==IdentityStatus.UNKNOWN for c in source.snapshot.contracts))
                for e in source.evidence:
                    self.assertTrue(e.page if e.kind=="PDF" else e.row)
                    if e.kind=="TABLE":
                        self.assertEqual(bool(e.sheet),ext=="xlsx")
                result = to_jsonable(reconcile(confirmed(source).source.snapshot,CUTOFF,True))
                assert_golden(self,result)
                # Translate golden logical evidence into all physical occurrences,
                # including both rows of the duplicated P-006 payment.
                source_map=json.loads((PUBLIC / "golden/source_map.json").read_text())
                docs={d.id:d for d in source.documents}
                def physical(logical):
                    target=source_map[logical]
                    if logical.startswith("DOC:"):
                        return {e.id for e in source.evidence if
                                docs[e.document_id].name==Path(target["file"]).name and e.page==target["page"]}
                    rows=target.get("rows",[target.get("row")])
                    return {e.id for e in source.evidence if
                            docs[e.document_id].name==Path(target[ext]).name and e.row in rows}
                reference={(f["type"],tuple(f["subjects"])):f for f in GOLD["findings"]}
                for f in result["findings"]:
                    expected=set().union(*(physical(x) for x in reference[(f["type"],tuple(f["subjects"]))]["evidence_ids"]))
                    self.assertTrue(expected)
                    self.assertEqual(set(f["evidence_ids"]),expected)

    def test_negative_invalid_registers(self):
        names=("conflicting_id","currency_eur","negative_amount","zero_amount","nan",
               "precision","invalid_date","missing_column")
        paths=[(None,f"negative/payments_{n}.csv") for n in names]
        paths += [(None,"negative/payments_formula.xlsx"),("negative/invoices_conflicting_approval.csv",None)]
        for inv,pay in paths:
            with self.subTest(inv=inv,pay=pay):
                with self.assertRaises(ImportIssue) as err:
                    prepare_import(uuid4(),*inputs(inv=inv,pay=pay))
                self.assertIn("file_name",err.exception.details)
                self.assertIn("row",err.exception.details)
                if pay and "conflicting_id" in pay:
                    self.assertEqual((err.exception.details["other_row"],err.exception.details["row"]),(7,12))

    def test_business_exceptions(self):
        for name, invoice, outstanding, unallocated in (
            ("supplier_mismatch","I-001","115000.00","215000.00"),
            ("unknown_invoice","I-001","115000.00","215000.00"),
            ("before_approval","I-002","200000.00","145000.00")):
            with self.subTest(case=name):
                s=prepare_import(uuid4(),*inputs(pay=f"negative/payments_{name}.csv"))
                r=to_jsonable(reconcile(confirmed(s).source.snapshot,CUTOFF,True))
                self.assertEqual(next(i["outstanding_amount"] for i in r["invoices"] if i["invoice_id"]==invoice),outstanding)
                self.assertEqual(r["summary"]["total_unallocated"],unallocated)

    def test_injection_is_data_only(self):
        s=prepare_import(uuid4(),*inputs(injection=True))
        self.assertTrue(all(c.identity_status==IdentityStatus.UNKNOWN for c in s.snapshot.contracts))
        assert_golden(self,to_jsonable(reconcile(confirmed(s).source.snapshot,CUTOFF,True)))

    def test_missing_contracts(self):
        s=prepare_import(uuid4(),*inputs(pdfs=False))
        self.assertEqual(len(s.warnings),4)
        self.assertEqual(len(s.evidence),19)
        self.assertTrue(all(c.identity_status==IdentityStatus.UNKNOWN for c in s.snapshot.contracts))

    def test_bad_filename_and_bad_pdf(self):
        inv,pay,pdfs=inputs()
        for bad in (FileInput("../C.pdf",pdfs[0].content),FileInput("C.pdf",b"%PDF-invalid")):
            with self.assertRaises(ImportIssue):
                prepare_import(uuid4(),inv,pay,(bad,))

    def test_xlsx_external_relationship_and_sparse_row(self):
        inv,pay,pdfs=inputs("xlsx")
        for kind in ("external","sparse"):
            buffer=BytesIO()
            with ZipFile(BytesIO(pay.content)) as src, ZipFile(buffer,"w") as dst:
                for name in src.namelist():
                    data=src.read(name)
                    if kind=="external" and name=="_rels/.rels":
                        data=data.replace(b"</Relationships>",b"<Relationship Id='rId99' Type='test' Target='https://example.invalid' TargetMode='External'/></Relationships>")
                    if kind=="sparse" and name=="xl/worksheets/sheet1.xml":
                        data=data.replace(b'r="2"',b'r="1048576"',1)
                    dst.writestr(name,data)
            with self.subTest(kind=kind),self.assertRaises(ImportIssue) as err:
                prepare_import(uuid4(),inv,replace(pay,content=buffer.getvalue()),pdfs)
            self.assertEqual(err.exception.code,"XLSX_XML_ACTIVE" if kind=="external" else "SHEET_SIZE")

    def test_fingerprint_order_and_renaming(self):
        inv,pay,pdfs=inputs()
        a=prepare_import(uuid4(),inv,pay,pdfs)
        b=prepare_import(uuid4(),replace(inv,name="renamed.csv"),pay,tuple(reversed(pdfs)))
        self.assertEqual(a.fingerprint,b.fingerprint)
        self.assertNotEqual(a.evidence[0].id,b.evidence[0].id)


def multipart(ext="csv", **kwargs):
    inv,pay,pdfs=inputs(ext,**kwargs)
    return [(k,(f.name,f.content,"application/octet-stream")) for k,f in
            [("invoices_file",inv),("payments_file",pay),*(("contracts",p) for p in pdfs)]]


async def make_dataset(c):
    r=await c.post("/api/v1/datasets",json={"name":"Demo"})
    assert r.status_code==201,r.text
    return "/api/v1/datasets/"+r.json()["id"]+"/revisions"


async def confirm_all(c, base, revision):
    for t in TERMS:
        d=next(x for x in revision["documents"] if x["contract_hint"]==t["contract_id"])
        ev=await c.get(f"{base}/documents/{d['id']}/evidence")
        e=next(x for x in ev.json()["items"] if x["page"]==t["source"]["page"])
        cmd={"expected_version":revision["version"],"identity_status":t["identity_status"],
             "term_type":t["term_type"],"source_doc_id":d["id"],"evidence_id":e["id"],
             "quote":t["source"]["quote"],"calendar_days":t["calendar_days"],"fixed_due_date":t["fixed_due_date"]}
        path=f"{base}/contracts/{t['contract_id']}/confirmation"
        result=await c.put(path,json=cmd)
        assert result.status_code==200,result.text
        stale=await c.put(path,json=cmd)
        assert stale.status_code==409,stale.text
        revision=result.json()
    return revision


async def exercise(c):
    url=await make_dataset(c)
    r=await c.post(url,files=multipart())
    assert r.status_code==201,r.text
    rev=r.json()
    base="/api/v1/revisions/"+rev["id"]
    assert rev["counts"]["confirmed_identities"]==0
    repeat=await c.post(url,files=multipart())
    assert repeat.status_code==200 and repeat.json()["id"]==rev["id"]
    forced=await c.post(url,files=multipart(),data={"force_new_draft":"true"},headers={"Idempotency-Key":"new1"})
    assert forced.status_code==201,forced.text
    force_id=forced.json()["id"]
    again=await c.post(url,files=multipart(),data={"force_new_draft":"true"},headers={"Idempotency-Key":"new1"})
    assert again.status_code==200 and again.json()["id"]==force_id
    clash=await c.post(url,files=multipart("xlsx"),data={"force_new_draft":"true"},headers={"Idempotency-Key":"new1"})
    assert clash.status_code==409,clash.text
    d=rev["documents"][0]
    evidence=(await c.get(f"{base}/documents/{d['id']}/evidence")).json()["items"][0]
    e=await c.get(f"{base}/evidence/{evidence['id']}")
    assert e.status_code==200 and e.json()["row"]==2
    cross=await c.get(f"/api/v1/revisions/{force_id}/evidence/{evidence['id']}")
    assert cross.status_code==404
    raw=await c.get(f"{base}/documents/{d['id']}/download")
    assert raw.status_code==200 and raw.content==inputs()[0].content
    bad=await c.put(f"{base}/contracts/C-001/confirmation",json={
        "expected_version":1,"identity_status":"VERIFIED","term_type":"CALENDAR_DAYS_AFTER_APPROVAL",
        "source_doc_id":d["id"],"evidence_id":evidence["id"],"quote":"fake","calendar_days":10})
    assert bad.status_code==422,bad.text
    body={"as_of":CUTOFF.isoformat(),"completeness_declared":True}
    assert (await c.post(f"{base}/reports",json=body)).status_code==409
    rev=await confirm_all(c,base,rev)
    sealed=await c.post(f"{base}/seal",json={"expected_version":rev["version"]})
    assert sealed.status_code==200 and sealed.json()["state"]=="SEALED",sealed.text
    assert (await c.post(f"{base}/seal",json={"expected_version":sealed.json()["version"]})).status_code==409
    out=await c.post(f"{base}/reports",json=body)
    assert out.status_code==201,out.text
    report=out.json()
    again=await c.post(f"{base}/reports",json=body)
    assert again.status_code==200 and again.json()==report
    assert (await c.get("/api/v1/reports/"+report["id"])).json()==report
    preliminary=await c.post(f"{base}/reports",json={**body,"completeness_declared":False})
    assert preliminary.status_code==201 and preliminary.json()["result"]["preliminary"]
    bad=await c.post(url,files=multipart(pay="negative/payments_nan.csv"))
    assert bad.status_code==422,bad.text
    assert len((await c.get(url)).json()["items"])==2
    for f in report["result"]["findings"]:
        for eid in f["evidence_ids"]:
            assert (await c.get(f"{base}/evidence/{eid}")).status_code==200
    return report


class APITests(unittest.IsolatedAsyncioTestCase):
    async def test_complete_workflow(self):
        async with client() as c:
            assert_golden(self,(await exercise(c))["result"])

    async def test_concurrent_import(self):
        async with client() as c:
            url=await make_dataset(c)
            results=await asyncio.gather(c.post(url,files=multipart()),c.post(url,files=multipart()))
            self.assertEqual(sorted(r.status_code for r in results),[200,201])
            self.assertEqual(results[0].json()["id"],results[1].json()["id"])
