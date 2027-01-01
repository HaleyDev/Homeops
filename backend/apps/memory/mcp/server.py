import logging
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from utils.mcp import MCPToolDescriptor
from utils.mcp.context import get_current_mcp_context

from .. import services
from ..services.retrieval import DEFAULT_TOP_K

logger = logging.getLogger(__name__)

mcp_server = MCPServer(
    name='memory',
    description='HomeOps shared memory retrieval and writing tools',
    log_level='WARNING',
)


def _current_user():
    ctx = get_current_mcp_context()
    user = ctx.user if ctx is not None else None
    if user is None or not getattr(user, 'is_active', True):
        return None
    return user


def _unauthenticated_error() -> dict[str, Any]:
    return {
        'status': 'error',
        'code': 'memory_unauthenticated',
        'error_message': 'Authenticated MCP user context is missing or inactive.',
    }


def search_memory(
    query: str | None = None,
    tags: list[str] | None = None,
    platform: str | None = None,
    top_k: int = DEFAULT_TOP_K,
    offset: int = 0,
) -> dict[str, Any]:
    """Search shared memories and return full documents (not isolated text chunks).

    Two usages in one tool:
    1. Semantic search: pass a non-empty `query` to match documents by vector similarity,
       optionally narrowed by `tags` and/or `platform`. Matching text chunks are grouped
       by document and the full latest document content is returned once per document.
    2. Direct metadata lookup: leave `query` null/empty and pass `tags` and/or `platform`
       to fetch matching full documents directly (ordered by most recently updated).

    Args:
        query: Optional natural language search query (up to 1000 characters).
        tags: Optional tag list; a document matches if it has ANY of the listed tags (OR).
        platform: Optional machine/platform name for exact match. Blank/null means no filter.
        top_k: Maximum number of documents to return (1 to 50, default 5).
        offset: Number of matching documents to skip for pagination (default 0).

    Returns:
        Dict with status ('success' or 'error'), mode ('vector' or 'filter'), total and items.
        Each item includes full content, tags, platform, versions, vectorization_status,
        updated_at and score (best cosine similarity when mode='vector', else null).
    """
    user = _current_user()
    if user is None:
        return _unauthenticated_error()
    try:
        return services.search_memory_documents(
            query=query,
            tags=tags,
            platform=platform,
            top_k=top_k,
            offset=offset,
        )
    except Exception:
        logger.exception('Memory MCP search_memory failed: user_id=%s', user.id)
        return {
            'status': 'error',
            'code': 'memory_internal_error',
            'error_message': 'Memory search failed unexpectedly. Please try again later.',
        }


def get_memory(ids: list[int]) -> dict[str, Any]:
    """Fetch full shared memory documents by their IDs in one batch.

    Args:
        ids: List of 1 to 50 positive memory document IDs. Duplicates are removed
            and the first-seen order is preserved.

    Returns:
        Dict with status, total, items (full document contents and metadata) and
        missing_ids listing requested IDs that do not exist or are inactive.
    """
    user = _current_user()
    if user is None:
        return _unauthenticated_error()
    try:
        return services.get_memory_documents(ids=ids)
    except Exception:
        logger.exception('Memory MCP get_memory failed: user_id=%s', user.id)
        return {
            'status': 'error',
            'code': 'memory_internal_error',
            'error_message': 'Failed to fetch memory documents. Please try again later.',
        }


def create_memory(
    title: str,
    content: str,
    tags: list[str] | None = None,
    platform: str | None = None,
) -> dict[str, Any]:
    """Create a new shared memory document and dispatch vectorization automatically.

    Use this to save a brand-new document. To modify an existing document, use
    update_memory with its id instead (Agent decides create vs update explicitly).

    Args:
        title: Document title (required, 1 to 200 characters after trimming).
        content: Full Markdown body of the memory (required, non-empty).
        tags: Optional tag list (up to 20 tags, each at most 50 characters).
        platform: Optional machine/platform identifier (up to 128 characters).
            Leave null/empty for general knowledge not tied to one machine.

    Returns:
        Dict with status 'success' and 'item' (the created document; inspect
        item.vectorization_status for background vectorization progress), or
        status 'error' with an English error_message and code.
    """
    user = _current_user()
    if user is None:
        return _unauthenticated_error()
    try:
        return services.create_memory_for_agent(
            user=user,
            title=title,
            content=content,
            tags=tags,
            platform=platform,
        )
    except Exception:
        logger.exception('Memory MCP create_memory failed: user_id=%s', user.id)
        return {
            'status': 'error',
            'code': 'memory_internal_error',
            'error_message': 'Failed to create memory. Please try again later.',
        }


def update_memory(
    id: int,
    title: str | None = None,
    content: str | None = None,
    tags: list[str] | None = None,
    platform: str | None = None,
) -> dict[str, Any]:
    """Update an existing shared memory document by its ID.

    Only the document owner or an administrator can update it. Updates return
    status 'locked' when a user is currently editing the document on the web UI,
    and are rejected while vectorization is in progress. Changing content (or
    updating a document that has no ready vectors yet) auto-dispatches vectorization.

    Args:
        id: ID of the existing memory document to update (required).
        title: New title; omit (null) to leave unchanged.
        content: New full Markdown body (replaces, does not append); omit (null) to leave unchanged.
        tags: New tag list replacing old tags; omit (null) to leave unchanged, pass [] to clear.
        platform: New platform identifier; omit (null) to leave unchanged, pass "" to clear to general.

    Returns:
        Dict with status ('success', 'locked' or 'error') and 'item' (updated document)
        or an English 'error_message' and 'code'.
    """
    user = _current_user()
    if user is None:
        return _unauthenticated_error()
    try:
        return services.update_memory_for_agent(
            user=user,
            document_id=id,
            title=title,
            content=content,
            tags=tags,
            platform=platform,
        )
    except Exception:
        logger.exception('Memory MCP update_memory failed: user_id=%s', user.id)
        return {
            'status': 'error',
            'code': 'memory_internal_error',
            'error_message': 'Failed to update memory. Please try again later.',
        }


_TOOL_FUNCS = (search_memory, get_memory, create_memory, update_memory)

for _fn in _TOOL_FUNCS:
    mcp_server.tool(name=_fn.__name__)(_fn)

TOOL_SPECS = (
    MCPToolDescriptor(
        name=search_memory.__name__,
        description=(search_memory.__doc__ or '').strip().splitlines()[0],
        read_only=True,
    ),
    MCPToolDescriptor(
        name=get_memory.__name__,
        description=(get_memory.__doc__ or '').strip().splitlines()[0],
        read_only=True,
    ),
    MCPToolDescriptor(
        name=create_memory.__name__,
        description=(create_memory.__doc__ or '').strip().splitlines()[0],
        read_only=False,
    ),
    MCPToolDescriptor(
        name=update_memory.__name__,
        description=(update_memory.__doc__ or '').strip().splitlines()[0],
        read_only=False,
    ),
)


def create_streamable_app():
    return mcp_server.streamable_http_app(
        streamable_http_path='/',
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
