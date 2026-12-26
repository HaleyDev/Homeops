from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class MCPRequestContext:
    user: Any
    api_key: Any = None
    default_agent_label: str = ''


_CURRENT_CONTEXT: ContextVar[MCPRequestContext | None] = ContextVar(
    'homeops_mcp_request_context', default=None
)


def get_current_mcp_context() -> MCPRequestContext | None:
    return _CURRENT_CONTEXT.get()


def set_current_mcp_context(context: MCPRequestContext) -> Token:
    return _CURRENT_CONTEXT.set(context)


def reset_current_mcp_context(token: Token) -> None:
    _CURRENT_CONTEXT.reset(token)
