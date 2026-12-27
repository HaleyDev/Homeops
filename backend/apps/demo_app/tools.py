from . import services


def build_demo_tools(user) -> list:
    """Local Python method tools bound to one user (same services, no MCP round-trip)."""

    def echo_context(message: str = '') -> dict:
        """回显消息并返回当前登录用户的身份信息（用户 ID、用户名），可用于验证当前调用身份。

        Args:
            message: 要回显的文本，留空时返回 pong。

        Returns:
            dict: 包含回显内容 message、当前用户 user_id、username 和调用时间戳。
        """
        return services.echo_context(user=user, message=message, agent_label='homeops_assistant')

    def get_service_status(service: str | None = None) -> dict:
        """查询演示环境中各组件（backend、db、redis、demo-worker）的运行状态，不传则返回全部组件。

        Args:
            service: 可选的组件名称，支持 backend、db、redis、demo-worker；不传时查询全部。

        Returns:
            dict: status 为 success 时 services 包含组件状态列表；组件不存在时返回 error。
        """
        return services.get_service_status(service=service)

    def add_numbers(a: float, b: float) -> dict:
        """计算两个数字 a 与 b 的和并返回加法表达式。

        Args:
            a: 第一个加数。
            b: 第二个加数。

        Returns:
            dict: 包含算式 expression 与结果 result。
        """
        return services.add_numbers(a=a, b=b)

    return [echo_context, get_service_status, add_numbers]
