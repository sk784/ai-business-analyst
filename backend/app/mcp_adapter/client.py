"""Local diagnostic client using the official MCP SDK; no LLM or paid API."""
import argparse
import asyncio
import json
import sys
from uuid import UUID

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def inspect(report_id:UUID,port:int,invoice_id:str|None):
    params=StdioServerParameters(command=sys.executable,
        args=["-m","app.mcp_adapter.server","--report-id",str(report_id),"--port",str(port)])
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            tools=await session.list_tools()
            print(json.dumps({"tools":[t.name for t in tools.tools]},ensure_ascii=False))
            calls=[("get_audit_summary",{})]
            if invoice_id:
                calls.append(("reconcile_invoice",{"invoice_id":invoice_id}))
            for name,args in calls:
                result=await session.call_tool(name,args)
                if result.isError or result.structuredContent is None:
                    # Server error content is intentionally fixed; do not echo arbitrary client failures.
                    print(f"{name}: MCP call failed",file=sys.stderr)
                    return 1
                print(json.dumps(result.structuredContent,ensure_ascii=False,indent=2))
    return 0


def main():
    parser=argparse.ArgumentParser(description="Inspect tools and a selected report through real MCP stdio")
    parser.add_argument("--report-id",type=UUID,required=True)
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--invoice-id")
    a=parser.parse_args()
    if not 1<=a.port<=65535:
        parser.error("port must be 1..65535")
    try:
        return asyncio.run(inspect(a.report_id,a.port,a.invoice_id))
    except Exception:
        print("MCP client failed; check local backend, report and dependencies.",file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
