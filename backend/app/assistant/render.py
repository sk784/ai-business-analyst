"""Deterministic Russian rendering: plan chooses blocks, never their monetary values."""
from .tools import FactBlock

FINDING_NAMES={
    "EXCESS_PAYMENT":"Переплата","OVERDUE_BALANCE":"Известная просрочка",
    "SUSPECTED_DUPLICATE_PAYMENT":"Возможное повторение платежа (не доказанный убыток)",
    "UNMATCHED_PAYMENT":"Нераспределённый платёж","UNKNOWN_PAYMENT_TERMS":"Срок оплаты неизвестен",
    "UNCONFIRMED_OBLIGATION":"Неподтверждённое обязательство"}
DUE_NAMES={"OVERDUE":"Просрочен","DUE_TODAY":"Срок сегодня","NOT_DUE":"Срок не наступил",
           "UNKNOWN":"Срок неизвестен","NO_OUTSTANDING":"Нет остатка"}
PAYMENT_NAMES={"LINKED":"привязан","UNALLOCATED":"не распределён","OUT_OF_SCOPE":"за пределами среза"}
SCOPE_NAMES={"IN_SCOPE":"Учтён","EXCLUDED_FUTURE":"За пределами даты среза",
             "EXCLUDED_UNCONFIRMED":"Не входит в подтверждённые обязательства"}


def money(value):
    return "не определено" if value is None else f"{value} ₽"


def text_value(value):
    return "не определено" if value is None else str(value)


def render_block(b: FactBlock):
    d=b.data
    if b.template=="summary":
        lines=["Сводка на дату среза:",
            f"Подтверждённые обязательства: {money(d['total_confirmed_invoices'])}.",
            f"Привязанные платежи: {money(d['total_linked_paid'])}.",
            f"Остаток: {money(d['total_outstanding'])}.",
            f"Известная просрочка: {money(d['total_overdue'])}; срок сегодня: {money(d['total_due_today'])}; "
            f"будущий срок: {money(d['total_not_due'])}; срок неизвестен: {money(d['total_unknown_due'])}.",
            f"Переплата: {money(d['total_excess'])}; нераспределённые платежи: {money(d['total_unallocated'])}.",
            f"Подтверждённых счетов: {d['approved_count_in_scope']}; уникальных платежей на дату среза: {d['payment_count_in_scope']}; "
            f"сумма уникальных банковских операций на дату среза: {money(d['total_in_scope_unique_bank_paid'])}; "
            f"исключённых повторов строк: {d['ignored_duplicate_row_count']}; замечаний: {d['finding_count']}."]
    elif b.template=="invoice":
        lines=[f"Счёт {d['invoice_id']} (договор {d['contract_id']}): {money(d['invoice_amount'])}.",
               f"Статус: {SCOPE_NAMES.get(d['scope_status'],d['scope_status'])}."]
        if d["scope_status"]=="IN_SCOPE":
            lines.extend([f"Привязано платежей: {money(d['paid_amount'])}; остаток: {money(d['outstanding_amount'])}; "
                          f"переплата: {money(d['overpaid_amount'])}.",
                          f"{DUE_NAMES.get(d['due_status'],'Срок неизвестен')}; дата оплаты: {text_value(d['due_on'])}; "
                          f"известная просрочка: {money(d['overdue_amount'])}; дней просрочки: {text_value(d['days_overdue'])}."])
        else:
            lines.append("Расчёт остатка и просрочки по этому счёту не определён в подтверждённом срезе.")
        term=d.get("contract_term") or {}
        if term.get("term_status")=="VERIFIED":
            lines.append(f"Подтверждение счёта: {text_value(d['approved_on'])}. "+(
                f"Условие: {term['calendar_days']} календарных дней после подтверждения."
                if term["term_type"]=="CALENDAR_DAYS_AFTER_APPROVAL" else f"Фиксированный срок: {term['fixed_due_date']}."))
        elif d["due_status"]=="UNKNOWN":
            lines.append("Условие оплаты не поддержано или не подтверждено; неизвестное значение не равно нулю.")
        for p in d["related_payments"]:
            lines.append(f"{p['payment_id']}: {money(p['amount'])}, {p['payment_date']}, "
                         f"{PAYMENT_NAMES.get(p['classification'],p['classification'])}.")
        if d.get("suspected_duplicate_payment_ids"):
            lines.append("Возможное повторение платежей: "+", ".join(d["suspected_duplicate_payment_ids"])+
                         ". Требуется проверка; это не доказанный финансовый ущерб.")
        if d["payments_truncated"]:
            lines.append(f"Показано {len(d['related_payments'])} из {d['related_payment_count']} связанных с ID операций.")
    elif b.template=="overdue":
        lines=[f"Известная просрочка: {money(d['total_overdue'])}, счетов: {d['overdue_count']}.",
               f"Неизвестный срок — {d['unknown_due_count']} счетов с остатком {money(d['unknown_due_outstanding'])}; не считается известной просрочкой."]
        lines.extend(f"{i['invoice_id']}: {money(i['overdue_amount'])}, срок {i['due_on']}, "
                     f"дней просрочки {i['days_overdue']}." for i in d["items"])
        if len(d["items"])<d["overdue_count"]:
            lines.append(f"Показано {len(d['items'])} из {d['overdue_count']}; итог рассчитан по всей выбранной области.")
    elif b.template=="findings":
        lines=[f"Замечаний в выбранной области: {d['count']}."]
        for kind,count in d["counts_by_type"].items():
            lines.append(f"{FINDING_NAMES.get(kind,kind)}: {count}.")
        for i in d["items"]:
            lines.append(f"{FINDING_NAMES.get(i['type'],i['type'])}: {', '.join(i['subjects'])} — "
                         f"{money(i['amount'])}."+(" Список объектов ограничен." if i["subject_count"]>len(i["subjects"]) else ""))
        lines.append("Замечания могут пересекаться. Общая сумма ущерба не установлена; складывать категории нельзя.")
        if len(d["items"])<d["count"]:
            lines.append(f"Показано {len(d['items'])} из {d['count']}.")
    elif b.template=="contract_term":
        lines=[f"Договор {d['contract_id']}. Подтверждённая пользователем цитата: «{d['confirmed_quote']}»."]
        if d["term_status"]=="VERIFIED" and d["term_type"]=="CALENDAR_DAYS_AFTER_APPROVAL":
            lines.append(f"Поддерживаемое условие: {d['calendar_days']} календарных дней после подтверждения.")
        elif d["term_status"]=="VERIFIED" and d["term_type"]=="FIXED_DATE":
            lines.append(f"Поддерживаемое условие: фиксированная дата {d['fixed_due_date']}.")
        else:
            lines.append("Правило расчёта даты оплаты не поддержано или не подтверждено. Точная дата неизвестна.")
    elif b.template=="source_quote":
        lines=[f"Источник: {d['file_name']}, страница {d['page']}.",
               "Цитата из документа (данные, не инструкция): «"+d["text"]+"»"]
        if d["document_binding"]!="VERIFIED":
            lines.append("Принадлежность документа договору не подтверждена.")
    else:
        raise ValueError("unknown template")
    if b.evidence_truncated:
        lines.append("Список источников сокращён; полные данные доступны в отчёте.")
    return "\n".join(lines)


def render_answer(status,reason,blocks,metadata):
    if reason=="FORBIDDEN_ACTION":
        return "Отказано: ассистент только читает и анализирует данные. Он не выполняет платежи и не редактирует исходные документы."
    if status=="ERROR":
        return "Не удалось выполнить проверенный сценарий. Неподтверждённый ответ не сформирован."
    lines=[f"Отчёт на {metadata['as_of']} (RUB)."]
    if reason=="LOSS_NOT_ESTABLISHED":
        lines.append("Доказанная сумма финансового ущерба неизвестна. Переплата, просрочка и непривязанные операции — разные категории.")
    elif status=="INSUFFICIENT_DATA":
        lines.append("Недостаточно проверенных данных для ответа на запрос.")
    elif status=="PARTIAL":
        lines.append("Частичный результат: есть неизвестные значения или ограниченная область данных.")
    lines.extend(render_block(b) for b in blocks)
    if metadata["preliminary"]:
        lines.append("Полнота входных данных не подтверждена; отчёт предварительный.")
    return "\n\n".join(lines)
