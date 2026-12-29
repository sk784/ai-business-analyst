"""Backend-validated tool arguments and structured agent decisions."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, TypeAdapter


BusinessID = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
ToolName = Literal["get_audit_summary", "reconcile_invoice", "get_overdue",
                   "list_findings", "search_contract_terms"]
Template = Literal["summary","invoice","overdue","findings","contract_term","source_quote"]


class StrictModel(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)


class SummaryArgs(StrictModel):
    pass


class InvoiceArgs(StrictModel):
    invoice_id: BusinessID


class OverdueArgs(StrictModel):
    supplier_id: BusinessID | None = None
    offset: StrictInt = Field(default=0,ge=0,le=20000)
    limit: StrictInt = Field(default=20,ge=1,le=20)


class FindingsArgs(StrictModel):
    invoice_id: BusinessID | None = None
    contract_id: BusinessID | None = None
    type: Literal["EXCESS_PAYMENT","OVERDUE_BALANCE","SUSPECTED_DUPLICATE_PAYMENT",
                  "UNMATCHED_PAYMENT","UNKNOWN_PAYMENT_TERMS","UNCONFIRMED_OBLIGATION"] | None = None
    supplier_id: BusinessID | None = None
    offset: StrictInt = Field(default=0,ge=0,le=20000)
    limit: StrictInt = Field(default=20,ge=1,le=20)


class SearchArgs(StrictModel):
    query: str = Field(min_length=1,max_length=500)
    contract_id: BusinessID | None = None
    supplier_id: BusinessID | None = None
    k: StrictInt = Field(default=5,ge=1,le=5)


ARGUMENTS={"get_audit_summary":SummaryArgs,"reconcile_invoice":InvoiceArgs,
           "get_overdue":OverdueArgs,"list_findings":FindingsArgs,"search_contract_terms":SearchArgs}

TOOL_DESCRIPTIONS={
    "get_audit_summary":"Сводка сохранённого отчёта: суммы по категориям и дата среза, не сумма убытков.",
    "reconcile_invoice":"Сохранённый результат по точному invoice_id, связанные и непривязанные платежи.",
    "get_overdue":"Известная просрочка и отдельно неизвестный срок; полный итог по фильтру, ограниченная страница.",
    "list_findings":"Замечания по типу/поставщику. Не суммировать их как ущерб.",
    "search_contract_terms":"Поиск точных фрагментов договора и подтверждённых условий; без генерации дат.",
}


def tool_catalog():
    return [{"name":name,"description":TOOL_DESCRIPTIONS[name],
             "parameters":schema.model_json_schema()} for name,schema in ARGUMENTS.items()]


class ToolCall(StrictModel):
    action: Literal["tool"]
    name: ToolName
    arguments: dict


class Selection(StrictModel):
    template: Template
    block_id: str = Field(pattern=r"^[0-9a-f-]{36}$")


class Finish(StrictModel):
    action: Literal["finish"]
    status: Literal["ANSWERED","PARTIAL","INSUFFICIENT_DATA"]
    reason: Literal["OK","NOT_ENOUGH_INFORMATION","LOSS_NOT_ESTABLISHED","UNSUPPORTED_QUESTION","FORBIDDEN_ACTION"]
    selections: list[Selection] = Field(max_length=12)


Decision=Annotated[ToolCall|Finish,Field(discriminator="action")]
DECISION=TypeAdapter(Decision)
