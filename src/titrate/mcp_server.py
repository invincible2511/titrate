"""Titrate as an MCP server: any AI tool that speaks MCP can find and read skills on demand.

Two small tools keep the standing cost low; a skill's text only enters the conversation when the AI asks for it.
Install with `pip install "titrate-ai[mcp]"` and run `titrate mcp` (stdio).
"""

from __future__ import annotations

from .catalog import Catalog


def build_server(catalog: Catalog | None = None):
    from mcp.server.fastmcp import FastMCP

    catalog = catalog or Catalog()
    server = FastMCP("titrate")

    @server.tool()
    def find_skill(request: str, limit: int = 3) -> list[dict]:
        """Find skills (tested how-to instructions) that fit a task, for writing, planning, reviewing or work in many professions. Returns name, one-line summary and score; read one with get_skill."""
        return catalog.find(request, limit)

    @server.tool()
    def get_skill(name: str, file: str = "") -> str:
        """Full instructions for a skill named by find_skill. Optional file: one of the skill's supporting files."""
        return catalog.read(name, file)

    return server


def main() -> None:
    build_server().run()
