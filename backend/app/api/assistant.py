"""Report-bound read-only tools and explicitly labelled offline assistant."""
from uuid import UUID

from fastapi import APIRouter,Header,Request,Response
from pydantic import Field
from app.assistant.contracts import StrictModel,tool_catalog,ToolName

router=APIRouter(prefix="/api/v1")


class AskBody(StrictModel):
    question: str=Field(min_length=1,max_length=1000)


@router.get("/reports/{report_id}/tools")
async def catalog(report_id:UUID,request:Request):
    await request.app.state.repository.get_report(report_id)
    return {"report_id":str(report_id),"tools":tool_catalog()}


@router.post("/reports/{report_id}/tools/{name}")
async def invoke(report_id:UUID,name:ToolName,body:dict,request:Request):
    return await request.app.state.assistant.tools(report_id,name,body)


@router.post("/reports/{report_id}/assistant/ask")
async def ask(report_id:UUID,body:AskBody,request:Request,response:Response,
              idempotency_key:str|None=Header(default=None)):
    result,created=await request.app.state.assistant.ask(report_id,body.question,idempotency_key)
    # Same 200 semantics for a new or replayed read-only operation.
    response.headers["X-Idempotent-Replay"]="false" if created else "true"
    return result


@router.get("/reports/{report_id}/assistant/runs/{run_id}")
async def trace(report_id:UUID,run_id:UUID,request:Request):
    return await request.app.state.assistant.trace(report_id,run_id)
