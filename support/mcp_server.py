"""Real stdio MCP server. Process is bound to one ticket by its operator."""
import os
from mcp.server.fastmcp import FastMCP
from . import db
from .tools import ScopedTools

mcp = FastMCP("Nimbus ticket-scoped support")

def scope():
    ticket_id = os.getenv("SUPPORT_MCP_TICKET_ID")
    if not ticket_id: raise ValueError("Operator must set SUPPORT_MCP_TICKET_ID before starting MCP")
    return ScopedTools(ticket_id)

@mcp.tool()
def get_customer() -> dict:
    """Read the customer attached to this MCP session's ticket."""
    return scope().customer()

@mcp.tool()
def get_order() -> dict:
    """Read only this ticket's order, restricted to its customer."""
    return {"order":scope().order()}

@mcp.tool()
def get_ticket() -> dict:
    """Read this session's ticket and workflow status."""
    return scope().record()

@mcp.tool()
def retrieve_policy() -> dict:
    """Search current versioned policies for this ticket's text."""
    return {"documents":scope().knowledge()}

if __name__ == "__main__":
    db.init()
    scope()
    mcp.run(transport="stdio")
