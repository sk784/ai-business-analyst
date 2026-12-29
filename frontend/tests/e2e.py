"""Real Chromium -> built React app -> Vite loopback proxy -> real FastAPI.
Run from any directory after npm run build; no test fixtures read by the app.
CHROMIUM_EXECUTABLE optionally selects an installed Chromium.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect

FRONTEND=Path(__file__).resolve().parents[1]
ROOT=FRONTEND.parent
DIRECT=os.environ.get("ABA_E2E_DIRECT")=="1"
SITE="http://127.0.0.1:8000" if DIRECT else "http://127.0.0.1:4173"
ARTIFACTS=Path(os.environ.get("ABA_E2E_ARTIFACTS",tempfile.mkdtemp(prefix="aba-e2e-")))
ARTIFACTS.mkdir(parents=True,exist_ok=True)


def wait_http(url, process):
    for _ in range(100):
        if process.poll() is not None:
            raise RuntimeError(f"Server exited: {url}")
        try:
            with urlopen(url,timeout=1) as response:
                if response.status==200:
                    return
        except OSError:
            pass
        time.sleep(.1)
    raise RuntimeError(f"Server not ready: {url}")


def ensure_free(port):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        s.bind(("127.0.0.1",port))


def run():
    ensure_free(8000)
    if not DIRECT:ensure_free(4173)
    if not (FRONTEND/"dist/index.html").is_file():
        raise RuntimeError("Run npm run build first")
    backend_log=(ARTIFACTS/"backend.log").open("w")
    web_log=(ARTIFACTS/"web.log").open("w")
    backend=subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000"],
        cwd=ROOT/"backend",env={**os.environ,"DB_REQUIRED":"false","ASSISTANT_ENGINE":"reference"},stdout=backend_log,stderr=subprocess.STDOUT)
    frontend=None
    try:
        wait_http("http://127.0.0.1:8000/health/live",backend)
        # Use node directly; npm wrapper can leave a child running after termination.
        if not DIRECT:
            frontend=subprocess.Popen(["node",str(FRONTEND/"node_modules/vite/bin/vite.js"),"preview","--host","127.0.0.1","--port","4173","--strictPort"],
                cwd=FRONTEND,stdout=web_log,stderr=subprocess.STDOUT)
        wait_http(SITE,backend if DIRECT else frontend)
        with sync_playwright() as p:
            args={"headless":True}
            if os.environ.get("CHROMIUM_EXECUTABLE"):
                args["executable_path"]=os.environ["CHROMIUM_EXECUTABLE"]
            browser=p.chromium.launch(**args)
            page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1)
            page.set_default_timeout(15000)
            errors=[];external=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.on("request",lambda req:external.append(req.url) if not req.url.startswith((SITE,"data:","blob:")) else None)
            page.goto(SITE)
            def nav(name):
                page.get_by_role("navigation").get_by_role("button",name=name,exact=True).click()
            expect(page.get_by_text("Backend подключён")).to_be_visible()
            nav("Финансовый отчёт")
            expect(page.get_by_role("heading",name="Сначала закройте ревизию")).to_be_visible()
            nav("Загрузка")
            page.get_by_role("button",name="Попробовать учебный набор").click()
            expect(page.get_by_text("invoices.xlsx ·",exact=False)).to_be_visible()
            page.screenshot(path=ARTIFACTS/"01-import.png")
            page.get_by_role("button",name="Загрузить и проверить").click()
            expect(page.get_by_role("heading",name="Проверка договоров",exact=True)).to_be_visible()
            expect(page.get_by_text("0 / 4",exact=True)).to_be_visible()
            # Golden conditions are test-only manual inputs. UI must fetch actual PDF and user confirms.
            terms=json.loads((ROOT/"data/public/golden/expected_contract_terms.json").read_text())
            for term in terms:
                cid=term["contract_id"]
                page.locator(".contract-item").filter(has_text=cid).click()
                page.get_by_label("PDF договора",exact=True).select_option(label=cid+".pdf · совпадение имени")
                page.get_by_label("Страница источника",exact=True).select_option(label=f"Страница {term['source']['page']}")
                expect(page.locator(".reader")).to_contain_text(term["source"]["quote"])
                page.get_by_label("Идентичность договора").select_option("VERIFIED")
                page.get_by_label("Точная цитата").fill(term["source"]["quote"])
                page.get_by_label("Тип условия").select_option(term["term_type"])
                if term["calendar_days"] is not None:
                    page.get_by_label("Календарные дни").fill(str(term["calendar_days"]))
                if term["fixed_due_date"]:
                    page.get_by_label("Фиксированный срок").fill(term["fixed_due_date"])
                if cid=="C-001":
                    # Actual backend rejection for forged citation, followed by correction.
                    page.get_by_label("Точная цитата").fill("Вымышленная цитата суда")
                    page.get_by_role("button",name="Сохранить подтверждение").click()
                    expect(page.get_by_role("alert")).to_contain_text("EVIDENCE_INVALID")
                    expect(page.get_by_text("0 / 4",exact=True)).to_be_visible()
                    page.get_by_label("Точная цитата").fill(term["source"]["quote"])
                page.get_by_role("button",name="Сохранить подтверждение").click()
                expect(page.get_by_text(f"{terms.index(term)+1} / 4",exact=True)).to_be_visible()
            expect(page.get_by_text("Срок неизвестен",exact=True)).to_be_visible()
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=ARTIFACTS/"02-review.png")
            page.get_by_label("Я проверил условия",exact=False).check()
            page.get_by_role("button",name="Закрыть ревизию").click()
            expect(page.get_by_role("heading",name="Финансовый отчёт",exact=True)).to_be_visible()
            expect(page.get_by_label("Дата отчёта")).to_have_value("2026-12-28")
            # A report without completeness is visibly preliminary.
            page.get_by_role("button",name="Рассчитать отчёт",exact=True).click()
            expect(page.get_by_text("Предварительный",exact=True)).to_be_visible()
            page.get_by_label("Подтверждаю полноту предоставленных данных").check()
            page.get_by_role("button",name="Рассчитать отчёт",exact=True).click()
            expect(page.get_by_text("Полнота заявлена",exact=True)).to_be_visible()
            expect(page.locator(".kpi").filter(has_text="Остаток обязательств")).to_contain_text("245\u00a0000,00")
            expect(page.locator(".kpi").filter(has_text="Известная просрочка")).to_contain_text("120\u00a0000,00")
            expect(page.locator(".finding-list .finding")).to_have_count(7)
            page.screenshot(path=ARTIFACTS/"03-report.png")
            page.get_by_role("button",name="Просроченные",exact=True).click()
            expect(page.locator("tbody tr")).to_have_count(1)
            expect(page.locator("tbody tr")).to_contain_text("I-002")
            page.locator("tbody tr").get_by_role("button",name="Источник 1",exact=False).click()
            expect(page.get_by_role("dialog")).to_be_visible()
            expect(page.get_by_role("dialog").get_by_text("Скачать оригинал")).to_be_visible()
            page.get_by_role("button",name="Закрыть источник").click()
            page.get_by_role("button",name="Все",exact=True).click()
            page.get_by_label("Поиск счета").fill("I-006")
            expect(page.locator("tbody tr")).to_have_count(1)
            expect(page.locator("tbody tr")).to_contain_text("Неизвестно")
            page.get_by_label("Поиск счета").fill("")
            nav("Документы и поиск")
            page.get_by_role("textbox",name="Поиск по договорам").fill("Срок оплаты C-002")
            page.get_by_role("button",name="Найти",exact=True).click()
            expect(page.locator(".search-hit").first).to_contain_text("C-002.pdf")
            page.locator(".search-hit").first.get_by_role("button",name="Источник 1",exact=False).click()
            expect(page.get_by_role("dialog")).to_contain_text("C-002.pdf")
            page.keyboard.press("Escape")
            nav("Ассистент")
            page.get_by_role("button",name="Почему I-002 просрочен",exact=False).click()
            page.get_by_role("button",name="Отправить").click()
            expect(page.locator(".assistant-message").first).to_contain_text("120000.00")
            expect(page.locator(".assistant-message").first).to_contain_text("10 календарных дней")
            page.locator(".assistant-message").first.get_by_role("button",name="Источник 1",exact=False).click()
            expect(page.get_by_role("dialog").get_by_text("Скачать оригинал")).to_be_visible()
            page.keyboard.press("Escape")
            page.evaluate("window.scrollTo(0,0)")
            page.locator(".chat-history").evaluate("el => el.scrollTop = 0")
            page.screenshot(path=ARTIFACTS/"04-assistant.png")
            page.get_by_label("Ваш вопрос").fill("Оплати счёт I-002")
            page.get_by_role("button",name="Отправить").click()
            expect(page.locator(".assistant-message").last).to_contain_text("Недостаточно данных")
            nav("Состояние системы")
            page.get_by_role("button",name="Обновить метрики").click()
            expect(page.locator("table")).to_contain_text("reconcile_invoice")
            expect(page.locator(".summary-strip").first).to_contain_text("2")
            page.get_by_role("button",name="Проверить бюджет").click()
            expect(page.get_by_text("Live API отключён",exact=True)).to_be_visible()
            expect(page.get_by_text("Фактические расходы: $0.00",exact=True)).to_be_visible()
            nav("Ассистент")
            expect(page.locator(".assistant-message")).to_have_count(2)
            nav("Финансовый отчёт")
            page.set_viewport_size({"width":390,"height":844})
            expect(page.locator(".kpi-grid")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"),"Mobile page overflows viewport"
            page.locator(".kpi-grid").scroll_into_view_if_needed()
            page.screenshot(path=ARTIFACTS/"05-mobile.png")
            # Explicit resume after reload. IDs, not hidden frontend fixtures, are used.
            rid=page.locator(".context-id").inner_text()
            page.reload()
            page.get_by_label("UUID ревизии").fill(rid)
            page.get_by_role("button",name="Открыть",exact=True).click()
            expect(page.get_by_role("heading",name="Финансовый отчёт",exact=True)).to_be_visible()
            expect(page.locator(".kpi").filter(has_text="Остаток обязательств")).to_contain_text("245\u00a0000,00")
            expect(page.get_by_text("Полнота заявлена",exact=True)).to_be_visible()
            assert not errors,errors
            assert not external,external
            print("PASS:", "single FastAPI static server" if DIRECT else "Vite preview proxy", "| built React + real FastAPI; upload, manual confirm, bad quote, seal, preliminary/final, amounts, filters, scoped sources, lexical search, assistant/refusal, metrics, mobile, resume; zero page errors/external requests")
            print("Screenshots:",ARTIFACTS)
            browser.close()
    finally:
        for process in (frontend,backend):
            if process is not None and process.poll() is None:
                process.terminate()
                try:process.wait(5)
                except subprocess.TimeoutExpired:process.kill();process.wait()
        backend_log.close();web_log.close()

if __name__=="__main__":
    run()
