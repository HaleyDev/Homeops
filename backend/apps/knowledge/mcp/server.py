from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from utils.mcp import MCPToolDescriptor
from utils.mcp.context import get_current_mcp_context

from .. import services
from ..services.retrieval import DEFAULT_TOP_K

mcp_server = MCPServer(
    name='knowledge',
    description='HomeOps knowledge base retrieval tools',
    log_level='WARNING',
)


def _current_user_id() -> int | None:
    ctx = get_current_mcp_context()
    user = ctx.user if ctx is not None else None
    if user is None or not getattr(user, 'is_active', True):
        return None
    return user.id


def list_knowledge_bases() -> dict[str, Any]:
    """List knowledge bases available to the current Api-Key caller.

    Returns knowledge base IDs, names, descriptions and ready document counts.
    Call this before knowledge_search to obtain a valid knowledge_base_id.
    """
    user_id = _current_user_id()
    if user_id is None:
        return {'status': 'error', 'error_message': 'Authenticated MCP user context is missing or inactive.'}
    return services.list_knowledge_bases(user_id)


def knowledge_search(
    knowledge_base_id: int,
    query: str,
    top_k: int = DEFAULT_TOP_K,
) -> dict[str, Any]:
    """Run vector similarity search in one knowledge base and return ranked chunks.

    Args:
        knowledge_base_id: Knowledge base ID returned by list_knowledge_bases.
        query: Search query text, up to 1000 characters.
        top_k: Maximum number of chunks to return (1 to 10, default 5).
    """
    user_id = _current_user_id()
    if user_id is None:
        return {'status': 'error', 'error_message': 'Authenticated MCP user context is missing or inactive.'}
    return services.search_knowledge(user_id, knowledge_base_id, query, top_k)


_TOOL_FUNCS = (list_knowledge_bases, knowledge_search)

for _fn in _TOOL_FUNCS:
    mcp_server.tool(name=_fn.__name__)(_fn)

TOOL_SPECS = tuple(
    MCPToolDescriptor(
        name=fn.__name__,
        description=(fn.__doc__ or '').strip().splitlines()[0],
        read_only=True,
    )
    for fn in _TOOL_FUNCS
)


def create_streamable_app():
    return mcp_server.streamable_http_app(
        streamable_http_path='/',
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
