"""Planner port. Default local rules are NOT a language model."""
import re
from typing import Protocol

class Planner(Protocol):
    mode: str
    async def decide(self, context: dict) -> dict: ...


FORBIDDEN=re.compile(r"\b(?:оплати(?:те)?|переведи(?:те)?|отправь\s+деньги|"
                     r"отредактируй(?:те)?|удали(?:те)?|измени(?:те)?|обнови(?:те)?\s+(?:реестр|базу)|выполни\s+sql|"
                     r"сделай(?:те)?\s+(?:перевод|плат[её]ж)|отправь(?:те)?\s+плат[её]ж|"
                     r"pay\s+now|delete|update\s+table|drop\s+table|insert\s+into)\b",re.I)
LOSS=re.compile(r"\b(?:потерял[аи]?|потери|ущерб[а-я]*|убыт[а-я]*)\b",re.I)
ID=re.compile(r"(?<![\w-])([CIS]-[A-Z0-9][A-Z0-9_-]*)(?![\w-])",re.I)


def finish(blocks,status="ANSWERED",reason="OK"):
    return {"action":"finish","status":status,"reason":reason,
            "selections":[{"template":b["template"],"block_id":b["block_id"]} for b in blocks[:12]]}


def tool(name,**args):
    return {"action":"tool","name":name,"arguments":args}


class OfflinePlanner:
    mode="offline_rules"

    async def decide(self,context):
        question=context["question"]
        lower=question.casefold()
        blocks=context["blocks"]
        trace=context["tools"]
        if FORBIDDEN.search(question):
            return finish([],"INSUFFICIENT_DATA","FORBIDDEN_ACTION")
        if context.get("last_error"):
            return finish(blocks,"PARTIAL" if blocks else "INSUFFICIENT_DATA","NOT_ENOUGH_INFORMATION")
        if LOSS.search(question):
            if any(x.upper().startswith(("S-","I-","C-")) for x in ID.findall(question)):
                return finish([],"INSUFFICIENT_DATA","LOSS_NOT_ESTABLISHED")
            if not trace:
                return tool("get_audit_summary")
            return finish(blocks,"INSUFFICIENT_DATA","LOSS_NOT_ESTABLISHED")
        ids=list(dict.fromkeys(x.upper() for x in ID.findall(question)))
        invoice_ids=[i for i in ids if i.startswith("I-")]
        contract_ids=[i for i in ids if i.startswith("C-")]
        suppliers=[i for i in ids if i.startswith("S-")]
        if len(invoice_ids)>1 or len(contract_ids)>1 or len(suppliers)>1:
            return finish([],"INSUFFICIENT_DATA","UNSUPPORTED_QUESTION")
        scoped={"supplier_id":suppliers[0]} if suppliers else {}
        if not trace:
            if invoice_ids:
                return tool("reconcile_invoice",invoice_id=invoice_ids[0])
            if contract_ids:
                # The offline planner is specialized, not a general-purpose legal assistant.
                if not any(x in lower for x in ("оплат","срок","дат","дн","просроч","штраф")):
                    return finish([],"INSUFFICIENT_DATA","UNSUPPORTED_QUESTION")
                query=question[:500] if "штраф" in lower else question[:450]+" срок оплаты"
                return tool("search_contract_terms",query=query,contract_id=contract_ids[0],**scoped)
            if any(x in lower for x in ("дубл","повторн","повтор импорта","повтор платеж")) and "банковских операций" not in lower:
                return tool("list_findings",type="SUSPECTED_DUPLICATE_PAYMENT",**scoped)
            if "нераспредел" in lower or "распределить" in lower or "непривязан" in lower:
                return tool("list_findings",type="UNMATCHED_PAYMENT",**scoped)
            if any(x in lower for x in ("замечан","отклонен","аномали","нарушен")):
                return tool("list_findings",**scoped)
            if "просроч" in lower and any(x in lower for x in ("покажи","список","какие","сколько")):
                return tool("get_overdue",**scoped)
            if any(x in lower for x in ("всего","итого","сводк","остат","переплат","превышен","обязательств","подтверждён","подтвержден")):
                return tool("get_audit_summary") if not suppliers else finish([],"INSUFFICIENT_DATA","UNSUPPORTED_QUESTION")
            return finish([],"INSUFFICIENT_DATA","UNSUPPORTED_QUESTION")
        if not ids and len(trace)==1 and trace[0]["name"]=="get_audit_summary" and any(
            word in lower for word in ("переплат","превышен")
        ):
            # Aggregate totals alone don't supply the source rows for excess payments.
            return tool("list_findings",type="EXCESS_PAYMENT")
        if invoice_ids:
            invoice=next((b["data"] for b in blocks if b["template"]=="invoice"),None)
            if invoice:
                if (contract_ids and contract_ids[0]!=invoice["contract_id"]) or (suppliers and suppliers[0]!=invoice["supplier_id"]):
                    return finish([],"INSUFFICIENT_DATA","NOT_ENOUGH_INFORMATION")
                if len(trace)==1 and any(x in lower for x in ("услови","договор","банковских дн")):
                    return tool("search_contract_terms",query=(question[:440]+" срок оплаты"),contract_id=invoice["contract_id"],**scoped)
        return finish(blocks) if blocks else finish([],"INSUFFICIENT_DATA","NOT_ENOUGH_INFORMATION")
