from utils.mcp import MCPDomainDescriptor, register_mcp_domain

from .server import TOOL_SPECS, create_streamable_app

register_mcp_domain(
    MCPDomainDescriptor(
        domain_key='demo',
        display_name='MCP 连通性演示',
        description='用于验证 MCP 挂载、Api-Key 鉴权与工具白名单的演示工具集（无数据库表）',
        tools=TOOL_SPECS,
        app_factory=create_streamable_app,
    )
)
