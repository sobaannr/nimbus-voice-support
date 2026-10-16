import asyncio
import os
import sys
import uuid
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from support import engine
from support.models import Submission

def test_real_stdio_mcp():
    tid=engine.submit(Submission(customer_id='cus_ada',order_id='ord_duplicate',message='Duplicate charge'),uuid.uuid4().hex)
    async def check():
        params=StdioServerParameters(command=sys.executable,args=['-m','support.mcp_server'],env=dict(os.environ,SUPPORT_MCP_TICKET_ID=tid))
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize()
                tools=await session.list_tools()
                assert {t.name for t in tools.tools}=={'get_customer','get_order','get_ticket','retrieve_policy'}
                order=await session.call_tool('get_order',{})
                assert not order.isError and 'ord_duplicate' in str(order.content)
                assert 'cus_ben' not in str(order.content)
    asyncio.run(check())
