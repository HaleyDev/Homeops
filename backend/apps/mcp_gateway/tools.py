from . import services


def build_mcp_gateway_tools(user) -> list:
    """Local Python method tools for querying the MCP app directory."""

    def list_mcp_apps() -> dict:
        """查询平台当前已开放的所有 MCP 应用（MCP 服务）列表。

        Returns:
            dict: status 为 success 时 items 包含每个 MCP 应用的 domain_key、display_name、
            description、url_path 和 tool_count；其中 domain_key 用于查询该应用的方法列表。
        """
        items = services.list_registered_mcp_apps()
        return {'status': 'success', 'total': len(items), 'items': items}

    def list_mcp_app_methods(domain_key: str) -> dict:
        """查询指定 MCP 应用（MCP 服务）下有哪些可调用的方法及其说明。

        Args:
            domain_key: MCP 应用的标识，例如 demo，可先调用 list_mcp_apps 获取。

        Returns:
            dict: status 为 success 时包含该应用的 domain_key、url_path 及 methods
            （每个方法的 name 和 description）；未找到时返回 error 和 available_domain_keys。
        """
        key = domain_key.strip() if isinstance(domain_key, str) else ''
        if not key:
            return {'status': 'error', 'error_message': 'domain_key 不能为空。'}

        detail = services.get_mcp_app_methods(key)
        if detail is None:
            apps = services.list_registered_mcp_apps()
            return {
                'status': 'error',
                'error_message': f'未找到 MCP 应用: {key}。',
                'available_domain_keys': [item['domain_key'] for item in apps],
            }

        methods = detail.pop('tools')
        return {
            'status': 'success',
            **detail,
            'total': len(methods),
            'methods': methods,
        }

    return [list_mcp_apps, list_mcp_app_methods]
