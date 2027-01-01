"""Unified ASGI entrypoint for the internal ``homeops-mcp`` service."""

import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')

import django  # noqa: E402

django.setup()

from utils.mcp import build_mcp_root_app, get_registered_domains  # noqa: E402


def _build_domain_apps() -> dict[str, object]:
    apps = {}
    for domain in get_registered_domains():
        if domain.app_factory is not None:
            apps[domain.domain_key] = domain.app_factory()
    return apps


app = build_mcp_root_app(_build_domain_apps())
