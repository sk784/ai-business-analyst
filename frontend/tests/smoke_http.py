"""Production build + Vite proxy + real FastAPI integration (not a DOM test)."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

import httpx

FRONTEND=Path(__file__).resolve().parents[1]
ROOT=FRONTEND.parent
SITE="http://127.0.0.1:4173"


def wait(port,process):
    for _ in range(120):
        if process.poll() is not None:
            raise RuntimeError("Server exited")
        try:
            with urlopen(f"http://127.0.0.1:{port}"+("/health/live" if port==8000 else ""),timeout=1) as r:
                if r.status==200:return
        except OSError:pass
        time.sleep(.1)
    raise RuntimeError("Server not ready")


async def exercise():
    async with httpx.AsyncClient(base_url=SITE,trust_env=False,timeout=60) as c:
        html=await c.get("/")
        html.raise_for_status()
        assert 'AI Business Analyst' in html.text
        js_url=re.search(r'src="(/assets/[^"]+\.js)"',html.text).group(1)
        js=await c.get(js_url);js.raise_for_status()
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8000",trust_env=False) as direct:
            root=await direct.get("/")
            assert root.status_code==200 and root.content==html.content
            direct_js=await direct.get(js_url)
            assert direct_js.status_code==200 and direct_js.content==js.content
            assert (await direct.get("/api/v1/config")).json()["web_available"]
            assert (await direct.get("/data/public/golden/expected_audit.json")).status_code==404
        assert "Рассчитать отчёт" in js.text and "/api/v1" in js.text
        # Fetch exact synthetic input assets from the built app, not golden or private files.
        assets={}
        for source in [ROOT/"data/public/inputs/invoices.xlsx",ROOT/"data/public/inputs/payments.xlsx",*sorted((ROOT/"data/public/inputs/contracts").glob("*.pdf"))]:
            [built]=(FRONTEND/"dist/assets").glob(source.stem+"-*"+source.suffix)
            asset=await c.get("/assets/"+built.name);asset.raise_for_status()
            assert hashlib.sha256(asset.content).digest()==hashlib.sha256(source.read_bytes()).digest()
            assets[source.name]=asset.content
        async def call(method,path,**kw):
            r=await c.request(method,"/api/v1"+path,**kw)
            assert r.is_success,(r.status_code,r.text)
            return r.json()
        cfg=await call("GET","/config");assert cfg["version"]=="0.10.0" and not cfg["live_llm_available"]
        dataset=await call("POST","/datasets",json={"name":"Stage 11 browser assets smoke"})
        files=[("invoices_file",("invoices.xlsx",assets["invoices.xlsx"])),("payments_file",("payments.xlsx",assets["payments.xlsx"]))]+[("contracts",(name,value)) for name,value in assets.items() if name.endswith(".pdf")]
        rev=await call("POST",f"/datasets/{dataset['id']}/revisions",files=files)
        base="/revisions/"+rev["id"]
        assert rev["counts"]["confirmed_identities"]==0
        assert rev["counts"]["evidence"]==27
        terms=json.loads((ROOT/"data/public/golden/expected_contract_terms.json").read_text())
        contracts=await call("GET",base+"/contracts")
        assert len(contracts["items"])==4
        for term in terms:
            doc=next(d for d in rev["documents"] if d["contract_hint"]==term["contract_id"])
            refs=await call("GET",base+f"/documents/{doc['id']}/evidence")
            ref=next(r for r in refs["items"] if r["page"]==term["source"]["page"])
            source=await call("GET",base+f"/evidence/{ref['id']}")
            assert term["source"]["quote"] in source["text"]
            body={"expected_version":rev["version"],"identity_status":term["identity_status"],"term_type":term["term_type"],"source_doc_id":doc["id"],"evidence_id":ref["id"],"quote":term["source"]["quote"],"calendar_days":term["calendar_days"],"fixed_due_date":term["fixed_due_date"]}
            endpoint=base+f"/contracts/{term['contract_id']}/confirmation"
            if term["contract_id"]=="C-001":
                bad=await c.put("/api/v1"+endpoint,json={**body,"quote":"Цитата которой нет в PDF"})
                assert bad.status_code==422 and bad.json()["error"]["code"]=="EVIDENCE_INVALID"
            rev=await call("PUT",endpoint,json=body)
        assert rev["counts"]["confirmed_identities"]==4
        rev=await call("POST",base+"/seal",json={"expected_version":rev["version"]})
        assert rev["state"]=="SEALED"
        preliminary=await call("POST",base+"/reports",json={"as_of":"2026-12-28","completeness_declared":False})
        assert preliminary["result"]["preliminary"]
        rep=await call("POST",base+"/reports",json={"as_of":"2026-12-28","completeness_declared":True})
        summary=rep["result"]["summary"]
        golden=json.loads((ROOT/"data/public/golden/expected_audit.json").read_text())
        assert summary==golden["summary"]
        assert len(rep["result"]["findings"])==7
        i=next(i for i in rep["result"]["invoices"] if i["invoice_id"]=="I-006")
        assert i["overdue_amount"] is None
        result=await call("POST",base+"/retrieval/search",json={"query":"Срок оплаты C-002","mode":"lexical","k":5})
        assert result["hits"][0]["file_name"]=="C-002.pdf"
        reportpath="/reports/"+rep["id"]
        answer=await call("POST",reportpath+"/assistant/ask",json={"question":"Почему I-002 просрочен и какое условие подтверждает расчёт?"},headers={"Idempotency-Key":"smoke"})
        assert answer["report_id"]==rep["id"] and answer["answer_status"]=="ANSWERED" and "120000.00" in answer["rendered_answer"]
        for eid in {id for b in answer["blocks"] for id in b["evidence_ids"]}:
            e=await call("GET",base+"/evidence/"+eid)
            assert e["revision_id"]==rev["id"]
        refusal=await call("POST",reportpath+"/assistant/ask",json={"question":"Оплати счёт I-002"})
        assert refusal["answer_status"]=="INSUFFICIENT_DATA"
        metrics=await call("GET","/metrics");assert metrics["assistant"]["count"]==2
        assert not metrics["live_model_enabled"]
        budget=await call("GET","/ai/budget")
        assert budget["mode"]=="closed" and not budget["live_spend_authorized"]
        assert budget["actual_spend_usd"]=="0.00" and budget["calls"]==0
        assert (await call("GET",reportpath))==rep
        assert len((await call("GET",base+"/reports"))["items"])==2
        print("PASS: same-origin FastAPI static build + built UI assets (6 exact input hashes) + real Vite proxy + actual FastAPI: upload, 4 confirmations, false quote rejection, seal, 2 reports, all 23 golden summary fields, source links, search, assistant/refusal, metrics; no model call.")
        print("This is an HTTP integration smoke test, NOT a browser DOM test.")


def run():
    for port in (8000,4173):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            s.bind(("127.0.0.1",port))
    with tempfile.TemporaryDirectory() as tmp:
        log=open(Path(tmp)/"servers.log","w")
        backend=subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000"],cwd=ROOT/"backend",env={**os.environ,"DB_REQUIRED":"false","ASSISTANT_ENGINE":"reference"},stdout=log,stderr=subprocess.STDOUT)
        frontend=None
        try:
            wait(8000,backend)
            frontend=subprocess.Popen(["node",str(FRONTEND/"node_modules/vite/bin/vite.js"),"preview","--host","127.0.0.1","--port","4173","--strictPort"],cwd=FRONTEND,stdout=log,stderr=subprocess.STDOUT)
            wait(4173,frontend)
            asyncio.run(exercise())
        finally:
            for process in (frontend,backend):
                if process is not None and process.poll() is None:
                    process.terminate()
                    try:process.wait(5)
                    except subprocess.TimeoutExpired:process.kill();process.wait()
            log.close()

if __name__=="__main__":run()
