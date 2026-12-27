from utils.mcp import MCPDomainDescriptor, register_mcp_domain

from .server import TOOL_SPECS, create_streamable_app

register_mcp_domain(
    MCPDomainDescriptor(
        domain_key='knowledge',
        display_name='知识库检索',
        description='查询当前 Api-Key 用户可用的知识库列表并执行向量相似度检索（只读）',
        tools=TOOL_SPECS,
        app_factory=create_streamable_app,
    )
)
