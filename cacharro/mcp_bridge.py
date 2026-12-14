"""Conecta Cacharro a servidores MCP remotos (Streamable HTTP): lista sus herramientas y las ejecuta."""
import asyncio
import json
import time

from mcp import Client
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

_cache: dict[str, tuple[float, list]] = {}
CACHE_S = 300


def _transport(server: dict):
    headers = {}
    if server.get("token"):
        tok = server["token"]
        headers["Authorization"] = tok if " " in tok else f"Bearer {tok}"
    return streamable_http_client(server["url"], http_client=create_mcp_http_client(headers=headers))


async def _list(server):
    async with Client(_transport(server)) as c:
        return (await c.list_tools()).tools


async def _call(server, name, args):
    async with Client(_transport(server)) as c:
        res = await c.call_tool(name, args)
    texts = [getattr(b, "text", None) or json.dumps(b.model_dump(), default=str) for b in (res.content or [])]
    out = "\n".join(texts) or json.dumps(getattr(res, "structured_content", None), default=str)
    if getattr(res, "is_error", False):
        raise RuntimeError(out)
    return out[:8000]


def list_tools(server: dict) -> list:
    """Devuelve [{name, description, input_schema}] (con caché de 5 min)."""
    hit = _cache.get(server["url"])
    if hit and time.time() - hit[0] < CACHE_S:
        return hit[1]
    tools = [{"name": t.name, "description": t.description or "", "input_schema": t.input_schema or {"type": "object"}}
             for t in asyncio.run(_list(server))]
    _cache[server["url"]] = (time.time(), tools)
    return tools


def call_tool(server: dict, name: str, args: dict) -> str:
    return asyncio.run(_call(server, name, args))
