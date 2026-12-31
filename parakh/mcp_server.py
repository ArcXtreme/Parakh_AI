"""The same tools over MCP, so another AI assistant can use them.

Run:  python -m parakh.mcp_server
"""
from mcp.server import MCPServer

import base64

from .bank import make_case
from .checks import run_checks
from .intake import from_pdf
from .risk import afford, score
from .rules import Rules

server = MCPServer("parakh")
rules = Rules()


@server.tool()
def demo_file(seed: int) -> dict:
    """Make an invented loan file: form, bank statement and payslips."""
    return make_case(seed)


@server.tool()
def read_statement_pdf(pdf_base64: str, password: str = "") -> dict:
    """Read a bank statement PDF and look inside it for signs of editing. Nothing is saved."""
    return from_pdf(base64.b64decode(pdf_base64), password)


@server.tool()
def check_documents(docs: dict) -> list[dict]:
    """Run every fixed check on a loan file and return what doesn't add up."""
    return run_checks(docs)


@server.tool()
def assess_loan(docs: dict) -> dict:
    """Affordability and risk band. Refused if the file contradicts itself."""
    if any(f["kind"] == "tamper" for f in run_checks(docs)):
        return {"refused": "The file contradicts itself, so a score would mean nothing."}
    r = score(docs)
    return {"affordability": afford(docs), "risk_band": r["band"], "reasons": r["reasons"]}


@server.tool()
def search_rules(query: str) -> list[dict]:
    """Search notes on RBI's fraud directions and AI guidance, and the sample lending policy."""
    return rules.search(query, 3)


if __name__ == "__main__":
    server.run()
