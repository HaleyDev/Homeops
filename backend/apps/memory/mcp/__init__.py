from utils.mcp import MCPDomainDescriptor, register_mcp_domain

from .server import TOOL_SPECS, create_streamable_app

register_mcp_domain(
    MCPDomainDescriptor(
        domain_key='memory',
        display_name='共享记忆',
        description='语义检索与按标签/机器获取整篇共享记忆文档，并支持创建和更新记忆（自动异步向量化）',
        tools=TOOL_SPECS,
        app_factory=create_streamable_app,
    )
)
