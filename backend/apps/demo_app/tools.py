from . import services


def build_demo_tools(user) -> list:
    """Local Python method tools bound to one user (same services, no MCP round-trip)."""

    def echo_context(message: str = '') -> dict:
        """回显消息并返回当前绑定用户的身份信息。"""
        return services.echo_context(user=user, message=message, agent_label='homeops_assistant')

    def get_service_status(service: str | None = None) -> dict:
        """获取演示服务运行状态。"""
        return services.get_service_status(service=service)

    def add_numbers(a: float, b: float) -> dict:
        """计算两个数字之和。"""
        return services.add_numbers(a=a, b=b)

    return [echo_context, get_service_status, add_numbers]
