from django.utils import timezone

_MOCK_SERVICES = (
    {'name': 'backend', 'status': 'running', 'cpu': '35%', 'memory': '62%'},
    {'name': 'db', 'status': 'running', 'cpu': '18%', 'memory': '81%'},
    {'name': 'redis', 'status': 'running', 'cpu': '8%', 'memory': '24%'},
    {'name': 'demo-worker', 'status': 'idle', 'cpu': '3%', 'memory': '15%'},
)


def echo_context(*, user, message: str = '', agent_label: str = '') -> dict:
    """Echo a message together with the authenticated caller identity from context."""
    return {
        'status': 'success',
        'domain': 'demo',
        'message': message or 'pong',
        'user_id': user.id,
        'username': getattr(user, 'username', ''),
        'agent_label': agent_label,
        'timestamp': timezone.now().isoformat(),
    }


def get_service_status(*, service: str | None = None) -> dict:
    """Return mock service statuses for MCP smoke tests (no real system calls)."""
    clean = (service or '').strip()
    if not clean:
        return {'status': 'success', 'total': len(_MOCK_SERVICES), 'services': list(_MOCK_SERVICES)}
    matched = [item for item in _MOCK_SERVICES if item['name'] == clean]
    if not matched:
        return {
            'status': 'error',
            'code': 'demo_service_not_found',
            'error_message': f"Unknown demo service '{clean}'. Available: backend, db, redis, demo-worker.",
        }
    return {'status': 'success', 'total': 1, 'services': matched}


def add_numbers(*, a: float, b: float) -> dict:
    """Add two numbers; verifies numeric JSON schema and structured output."""
    return {
        'status': 'success',
        'expression': f'{a} + {b}',
        'result': a + b,
    }
