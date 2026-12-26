from utils.mcp.registry import get_registered_domain, get_registered_domains


def list_registered_mcp_domains() -> list[dict]:
    """Return all registered MCP domains; registration alone exposes them."""
    domains = sorted(get_registered_domains(), key=lambda item: item.domain_key)
    return [domain.as_public_dict() for domain in domains]


def list_registered_mcp_apps() -> list[dict]:
    """Return lightweight MCP app summaries without expanding tool details."""
    domains = sorted(get_registered_domains(), key=lambda item: item.domain_key)
    return [
        {
            'domain_key': domain.domain_key,
            'display_name': domain.display_name,
            'description': domain.description,
            'url_path': f'/mcp/{domain.domain_key}',
            'tool_count': len(domain.tools),
        }
        for domain in domains
    ]


def get_mcp_app_methods(domain_key: str) -> dict | None:
    """Return method names and descriptions for one MCP app, or None if missing."""
    domain = get_registered_domain(domain_key)
    if domain is None:
        return None
    return {
        'domain_key': domain.domain_key,
        'display_name': domain.display_name,
        'url_path': f'/mcp/{domain.domain_key}',
        'tools': [
            {'name': tool.name, 'description': tool.description}
            for tool in domain.tools
        ],
    }
