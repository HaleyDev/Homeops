from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from utils.mcp import MCPToolDescriptor
from utils.mcp.context import get_current_mcp_context

from .. import services

mcp_server = MCPServer(
    name='demo',
    description='HomeOps MCP connectivity verification tools',
    log_level='WARNING',
)


def echo_context(message: str = '') -> dict[str, Any]:
    """Echo message and return current Api-Key caller identity (user_id, username, agent_label)."""
    ctx = get_current_mcp_context()
    if ctx is None or ctx.user is None:
        raise ValueError('Authenticated MCP request context is missing.')
    return services.echo_context(user=ctx.user, message=message, agent_label=ctx.default_agent_label)


def get_service_status(service: str | None = None) -> dict[str, Any]:
    """Get mock HomeOps service statuses for testing MCP read calls."""
    return services.get_service_status(service=service)


def add_numbers(a: float, b: float) -> dict[str, Any]:
    """Add two numbers and return expression and result."""
    return services.add_numbers(a=a, b=b)


_TOOL_FUNCS = (echo_context, get_service_status, add_numbers)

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
