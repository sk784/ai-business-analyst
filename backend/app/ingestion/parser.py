"""Strict CSV/XLSX parsing and page-preserving PDF text. No automatic contract confirmation."""
from collections.abc import Iterator
import csv
from dataclasses import replace, fields
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import PurePosixPath
import re
import stat
from uuid import UUID
from zipfile import BadZipFile, ZipFile
from xml.etree import ElementTree as ET

from openpyxl import load_workbook
from pypdf import PdfReader

from app.domain.models import (
    ApprovalStatus, Contract, DomainError, IdentityStatus, Invoice, Payment, Snapshot,
    TermStatus, TermType, ID_PATTERN,
)
from .models import (
    Evidence, FileInput, ImportIssue, PreparedImport, Role, SourceDocument,
    evidence_id, make_document,
)

MAX_FILE = 10 * 1024 * 1024
MAX_TOTAL = 50 * 1024 * 1024
MAX_ROWS = 5000
MAX_PDFS = 20
MAX_PAGES = 30
MAX_TEXT = 1024 * 1024
MAX_ZIP = 40 * 1024 * 1024
MAX_FIELD = 8192
INVOICES = (
    "invoice_id", "supplier_id", "supplier_name", "contract_id", "invoice_date",
    "approval_status", "approved_on", "amount", "currency",
)
PAYMENTS = ("payment_id", "supplier_id", "invoice_id", "payment_date", "amount", "currency", "purpose")
MONEY = re.compile(r"[0-9]{1,12}(?:\.[0-9]{1,2})?\Z")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")


def issue(code, msg, file, row=None, field=None, **kw):
    return ImportIssue(code, msg, file=file.name, row=row, field=field, **kw)


def check_file(file: FileInput) -> str:
    name = file.name
    if not isinstance(name, str) or not name or len(name) > 160 or (
        "/" in name or "\\" in name or any(ord(c) < 32 or ord(c) == 127 for c in name)
    ) or name in {".", ".."}:
        raise ImportIssue("BAD_FILENAME", "Недопустимое имя файла")
    if not file.content or len(file.content) > MAX_FILE:
        raise issue("FILE_SIZE", "Пустой или слишком большой файл", file, status=413)
    return PurePosixPath(name).suffix.lower()


def check_headers(headers, expected, file):
    if len(headers) != len(expected) or set(headers) != set(expected):
        raise issue("HEADERS", "Колонки не соответствуют формату реестра", file, 1)


def csv_rows(file: FileInput, expected) -> Iterator[tuple[int, int, dict]]:
    try:
        decoded = file.content.decode("utf-8-sig", errors="strict")
        reader = csv.reader(StringIO(decoded, newline=""), strict=True)
        headers = next(reader, None)
        check_headers(headers or [], expected, file)
        record = 1
        while True:
            row = reader.line_num + 1
            try:
                values = next(reader)
            except StopIteration:
                break
            record += 1
            if not values or all(v == "" for v in values):
                continue
            if len(values) != len(headers):
                raise issue("ROW_WIDTH", "Неверное количество полей", file, row)
            if any("\x00" in v or len(v) > MAX_FIELD for v in values):
                raise issue("FIELD_SIZE", "Недопустимое значение ячейки", file, row)
            yield record, row, dict(zip(headers, values))
    except (UnicodeError, csv.Error):
        raise issue("CSV_INVALID", "Невалидный UTF-8 CSV", file) from None


def check_zip(file: FileInput, max_columns: int):
    if not file.content.startswith(b"PK\x03\x04"):
        raise issue("XLSX_SIGNATURE", "Не является XLSX", file, status=415)
    try:
        with ZipFile(BytesIO(file.content)) as z:
            infos = z.infolist()
            if len(infos) > 2000 or sum(i.file_size for i in infos) > MAX_ZIP:
                raise issue("ZIP_SIZE", "Превышен лимит распаковки XLSX", file, status=413)
            names = set()
            for i in infos:
                path = PurePosixPath(i.filename)
                lower = i.filename.lower()
                if (path.is_absolute() or ".." in path.parts or "\\" in i.filename
                        or i.filename in names or stat.S_ISLNK(i.external_attr >> 16)
                        or i.flag_bits & 1):
                    raise issue("ZIP_ENTRY", "Небезопасная структура ZIP", file)
                names.add(i.filename)
                if i.file_size > max(1, i.compress_size) * 100:
                    raise issue("ZIP_RATIO", "Превышен коэффициент сжатия XLSX", file, status=413)
                if any(x in lower for x in ("vbaproject", "externallinks", "embeddings/", "activex/")):
                    raise issue("XLSX_ACTIVE", "Активное или внешнее содержимое XLSX", file)
                if lower.endswith((".xml", ".rels")):
                    content = z.read(i)
                    # Reject non-UTF8 XML (including UTF-16) and all DTD/ENTITY declarations.
                    try:
                        xml = content.decode("utf-8-sig")
                    except UnicodeError:
                        raise issue("XLSX_XML_ENCODING", "Допускается UTF-8 XML", file) from None
                    upper = xml.upper()
                    if "<!DOCTYPE" in upper or "<!ENTITY" in upper or "\x00" in xml:
                        raise issue("XLSX_XML_ACTIVE", "Недопустимое XML содержимое", file)
                    if lower.startswith("xl/worksheets/") and lower.endswith(".xml"):
                        root = ET.fromstring(xml)
                        for el in root.iter():
                            tag = el.tag.rsplit("}", 1)[-1]
                            if tag == "row" and "r" in el.attrib:
                                row_no = int(el.attrib["r"])
                                if not 1 <= row_no <= MAX_ROWS + 1:
                                    raise issue("SHEET_SIZE", "Превышены размеры листа", file, status=413)
                            if tag == "c" and "r" in el.attrib:
                                match = re.fullmatch(r"([A-Z]+)([0-9]+)", el.attrib["r"])
                                if not match or len(match[1]) != 1 or not 1 <= int(match[2]) <= MAX_ROWS + 1 or ord(match[1])-64 > max_columns:
                                    raise issue("SHEET_SIZE", "Превышены размеры листа", file, status=413)
                    if lower.endswith(".rels"):
                        root = ET.fromstring(xml)
                        if any(e.attrib.get("TargetMode", "").lower() == "external" for e in root.iter()):
                            raise issue("XLSX_XML_ACTIVE", "Внешняя связь XLSX", file)
                    if lower == "[content_types].xml" and (
                        "macroenabled" in xml.lower() or "spreadsheetml.sheet.main+xml" not in xml
                    ):
                        raise issue("XLSX_CONTENT_TYPE", "Неподдерживаемый тип книги", file)
            if not {"[Content_Types].xml", "xl/workbook.xml"}.issubset(names):
                raise issue("XLSX_STRUCTURE", "Невалидная структура XLSX", file)
    except ImportIssue:
        raise
    except (BadZipFile, OSError, RuntimeError, ValueError, ET.ParseError):
        raise issue("XLSX_INVALID", "Невалидный архив XLSX", file) from None


def xlsx_rows(file: FileInput, expected, sheet) -> Iterator[tuple[int, int, dict]]:
    check_zip(file, len(expected))
    wb = None
    try:
        wb = load_workbook(BytesIO(file.content), read_only=True, data_only=False, keep_links=False)
        if wb.sheetnames != [sheet]:
            raise issue("SHEET", f"Требуется единственный лист {sheet}", file)
        ws = wb[sheet]
        if ws.max_row and ws.max_row > MAX_ROWS + 1 or ws.max_column and ws.max_column > len(expected):
            raise issue("SHEET_SIZE", "Превышены размеры листа", file, status=413)
        # Ignore unreliable dimension metadata; actual rows/columns must be checked too.
        ws.reset_dimensions()
        headers = None
        for row, cells in enumerate(ws.iter_rows(), 1):
            if row > MAX_ROWS + 1 or len(cells) > len(expected):
                raise issue("SHEET_SIZE", "Превышены размеры листа", file, row, status=413)
            if any(c.data_type in {"f", "e"} for c in cells):
                raise issue("XLSX_FORMULA", "Формула или ошибка Excel не допускается", file, row)
            values = [c.value for c in cells]
            if any(isinstance(v, str) and ("\x00" in v or len(v) > MAX_FIELD) for v in values):
                raise issue("FIELD_SIZE", "Недопустимая ячейка", file, row)
            if headers is None:
                headers = values
                check_headers(headers, expected, file)
                continue
            if all(v is None or v == "" for v in values):
                continue
            # Missing trailing cells become None; required fields still validated below.
            values.extend([None] * (len(headers) - len(values)))
            yield row, row, dict(zip(headers, values))
        if headers is None:
            raise issue("HEADERS", "Нет заголовков", file, 1)
    except ImportIssue:
        raise
    except Exception:
        raise issue("XLSX_INVALID", "Не удалось прочитать XLSX", file) from None
    finally:
        if wb is not None:
            wb.close()


def text(value, *, optional=False):
    if optional and (value is None or value == ""):
        return None
    if not isinstance(value, str):
        raise ValueError("Expected a string")
    return value


def calendar_date(value, *, optional=False):
    if optional and (value is None or value == ""):
        return None
    if type(value) is datetime and value.time() == time(0, 0) and value.tzinfo is None:
        return value.date()
    if type(value) is date:
        return value
    if not isinstance(value, str) or not ISO_DATE.fullmatch(value):
        raise ValueError("Calendar date must be YYYY-MM-DD")
    return date.fromisoformat(value)


def amount(value):
    if type(value) not in {str, int, float, Decimal}:
        raise ValueError("Expected decimal amount")
    string = str(value)
    if not MONEY.fullmatch(string):
        raise ValueError("Expected positive decimal with at most 2 digits after point")
    return Decimal(string)


def display_value(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return str(v)


def parse_register(revision: UUID, file: FileInput, role: Role):
    ext = check_file(file)
    expected = INVOICES if role == Role.INVOICES else PAYMENTS
    sheet = role.value.lower()
    if ext == ".csv":
        rows = csv_rows(file, expected)
        mime = "text/csv"
    elif ext == ".xlsx":
        rows = xlsx_rows(file, expected, sheet)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        raise issue("REGISTER_TYPE", "Требуется CSV или XLSX", file, status=415)
    doc = make_document(revision, role, file, mime)
    parsed, evidence = [], []
    identities = {}
    supplier_names, owners = {}, {}
    for record, row, values in rows:
        if len(parsed) >= MAX_ROWS:
            raise issue("ROW_LIMIT", "Слишком много строк реестра", file, row, status=413)
        ev_id = evidence_id(doc, f"row:{row}:record:{record}")
        ev = Evidence(ev_id, doc.id, "TABLE", sheet=sheet if ext == ".xlsx" else None,
                      record=record, row=row,
                      values=tuple((col, display_value(values[col])) for col in expected))
        try:
            if role == Role.INVOICES:
                item = Invoice(text(values["invoice_id"]), text(values["supplier_id"]),
                               text(values["supplier_name"]), text(values["contract_id"]),
                               calendar_date(values["invoice_date"]), ApprovalStatus(values["approval_status"]),
                               calendar_date(values["approved_on"], optional=True), amount(values["amount"]),
                               text(values["currency"]), (ev_id,))
                key = item.invoice_id
            else:
                item = Payment(text(values["payment_id"]), text(values["supplier_id"], optional=True),
                               text(values["invoice_id"], optional=True), calendar_date(values["payment_date"]),
                               amount(values["amount"]), text(values["currency"]),
                               text(values["purpose"], optional=True) or "", (ev_id,))
                key = item.payment_id
        except (DomainError, ValueError, TypeError, InvalidOperation):
            raise issue("INVALID_ROW", "Некорректные данные строки реестра", file, row) from None
        if key in identities:
            old, old_row = identities[key]
            if any(getattr(old, f.name) != getattr(item, f.name)
                   for f in fields(item) if f.name != "evidence_ids"):
                raise issue("CONFLICTING_ID", "Одинаковый ID с разными данными", file, row,
                            other_row=old_row)
        else:
            identities[key] = (item, row)
        if isinstance(item, Invoice):
            for index, k, v in (
                (supplier_names, item.supplier_id, item.supplier_name),
                (owners, item.contract_id, item.supplier_id),
            ):
                if k in index and index[k][0] != v:
                    raise issue("IDENTITY_CONFLICT", "Несогласованная идентичность", file, row,
                                other_row=index[k][1])
                index.setdefault(k, (v, row))
        # Retain physical occurrences. Domain merges equivalent IDs and their evidence.
        parsed.append(item)
        evidence.append(ev)
    return doc, tuple(parsed), tuple(evidence)


def parse_pdf(revision: UUID, file: FileInput):
    if check_file(file) != ".pdf" or not file.content.startswith(b"%PDF-"):
        raise issue("PDF_TYPE", "Требуется PDF с корректной сигнатурой", file, status=415)
    hint = PurePosixPath(file.name).stem
    if not ID_PATTERN.fullmatch(hint):
        hint = None
    try:
        reader = PdfReader(BytesIO(file.content), strict=True)
        if reader.is_encrypted:
            raise issue("PDF_ENCRYPTED", "Зашифрованный PDF не поддерживается", file)
        root = reader.trailer["/Root"]
        if any(k in root for k in ("/OpenAction", "/AA", "/AcroForm", "/Names")):
            raise issue("PDF_ACTIVE", "PDF с активными элементами не поддерживается", file)
        if not 1 <= len(reader.pages) <= MAX_PAGES:
            raise issue("PDF_PAGES", "Недопустимое количество страниц PDF", file, status=413)
        pages, total = [], 0
        for i, page in enumerate(reader.pages, 1):
            if any(k in page for k in ("/AA", "/Annots")):
                raise issue("PDF_ACTIVE", "PDF с аннотациями или действиями не поддерживается", file)
            # Text is data only. No rendering/actions/LLM at import.
            val = " ".join((page.extract_text() or "").split()).replace("\x00", "")
            total += len(val.encode("utf-8"))
            if total > MAX_TEXT:
                raise issue("PDF_TEXT_LIMIT", "Слишком много текста PDF", file, status=413)
            pages.append((i, val))
    except ImportIssue:
        raise
    except Exception:
        raise issue("PDF_INVALID", "Не удалось прочитать PDF", file) from None
    state = "PARSED" if all(t for _, t in pages) else "NEEDS_REVIEW"
    doc = make_document(revision, Role.CONTRACT, file, "application/pdf", hint, state)
    evidence = tuple(Evidence(evidence_id(doc, f"page:{i}"), doc.id, "PDF", page=i, text=val)
                     for i, val in pages)
    return doc, evidence


def prepare_import(revision: UUID, invoice_file: FileInput, payment_file: FileInput,
                   contracts: tuple[FileInput, ...]) -> PreparedImport:
    files = (invoice_file, payment_file, *contracts)
    if len(contracts) > MAX_PDFS or sum(len(f.content) for f in files) > MAX_TOTAL:
        raise ImportIssue("IMPORT_SIZE", "Превышен лимит пакета документов", status=413)
    for f in files:
        check_file(f)
    invdoc, invoices, ev1 = parse_register(revision, invoice_file, Role.INVOICES)
    paydoc, payments, ev2 = parse_register(revision, payment_file, Role.PAYMENTS)
    docs, all_ev = [invdoc, paydoc], [*ev1, *ev2]
    warnings, hashes = [], set()
    for file in contracts:
        doc, evidence = parse_pdf(revision, file)
        if doc.sha256 in hashes:
            raise issue("DUPLICATE_PDF", "Одинаковый PDF в пакете", file)
        hashes.add(doc.sha256)
        docs.append(doc)
        all_ev.extend(evidence)
        if doc.parse_state != "PARSED":
            warnings.append(f"PDF_NEEDS_REVIEW:{doc.name}")
    # A filename is only a hint. Never confirm identity or terms from file name.
    by_contract = {i.contract_id: i.supplier_id for i in invoices}
    terms = tuple(Contract(cid, sid, IdentityStatus.UNKNOWN, TermType.UNKNOWN, TermStatus.NEEDS_REVIEW)
                  for cid, sid in sorted(by_contract.items()))
    hints = {d.contract_hint for d in docs if d.role == Role.CONTRACT}
    warnings.extend(f"CONTRACT_DOCUMENT_MISSING:{cid}" for cid in sorted(set(by_contract) - hints))
    # Order and filenames do not change the byte identity of the import.
    fingerprint = sha256("\n".join(sorted(f"{d.role}:{d.sha256}" for d in docs)).encode()).hexdigest()
    return PreparedImport(revision, fingerprint, Snapshot(invoices, payments, terms),
                          tuple(docs), tuple(all_ev), tuple(warnings))
