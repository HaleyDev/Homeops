import importlib
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

_APP_MODULE_PREFIX = 'apps.'

_domains: dict[str, 'MCPDomainDescriptor'] = {}
_discovery_lock = threading.Lock()
_discovered = False


@dataclass(frozen=True)
class MCPToolDescriptor:
    name: str
    description: str = ''
    read_only: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'description': self.description,
            'read_only': self.read_only,
        }


@dataclass(frozen=True)
class MCPDomainDescriptor:
    domain_key: str
    display_name: str
    description: str = ''
    tools: tuple[MCPToolDescriptor, ...] | list[MCPToolDescriptor] = field(default_factory=tuple)
    app_factory: Callable[[], Any] | None = None

    def as_public_dict(self) -> dict[str, Any]:
        return {
            'domain_key': self.domain_key,
            'display_name': self.display_name,
            'description': self.description,
            'url_path': f'/mcp/{self.domain_key}',
            'tools': [tool.as_dict() for tool in self.tools],
        }


def register_mcp_domain(descriptor: MCPDomainDescriptor) -> None:
    if not descriptor.domain_key or '/' in descriptor.domain_key or ' ' in descriptor.domain_key:
        raise ValueError(f'Invalid MCP domain key: {descriptor.domain_key!r}')
    normalized = MCPDomainDescriptor(
        domain_key=descriptor.domain_key,
        display_name=descriptor.display_name,
        description=descriptor.description,
        tools=tuple(descriptor.tools),
        app_factory=descriptor.app_factory,
    )
    existing = _domains.get(normalized.domain_key)
    if existing is not None and existing != normalized:
        raise ValueError(f'MCP domain already registered: {normalized.domain_key}')
    _domains[normalized.domain_key] = normalized


def autodiscover_mcp_domains() -> None:
    """Import ``<app>.mcp`` of every ``apps.*`` app once so it self-registers."""
    global _discovered
    with _discovery_lock:
        if _discovered:
            return
        from django.apps import apps as django_apps

        for app_config in django_apps.get_app_configs():
            if not app_config.name.startswith(_APP_MODULE_PREFIX):
                continue
            target_module = f'{app_config.name}.mcp'
            try:
                importlib.import_module(target_module)
            except ModuleNotFoundError as exc:
                if exc.name != target_module:
                    raise
        _discovered = True


def get_registered_domains() -> list[MCPDomainDescriptor]:
    autodiscover_mcp_domains()
    return list(_domains.values())


def get_registered_domain(domain_key: str) -> MCPDomainDescriptor | None:
    autodiscover_mcp_domains()
    return _domains.get(domain_key)
