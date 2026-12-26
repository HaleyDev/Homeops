from contextlib import AsyncExitStack, asynccontextmanager

from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Match, Mount, Route, get_route_path

from .auth import ApiKeyAuthMiddleware


class _DomainMount(Mount):
    """Mount that also serves the bare prefix path at child ``/`` without a 307."""

    def matches(self, scope):
        match, child_scope = super().matches(scope)
        if match is Match.NONE and scope.get('type') == 'http':
            if get_route_path(scope) == self.path:
                return Match.FULL, {
                    'path': '/',
                    'root_path': scope.get('root_path', '') + self.path,
                }
        return match, child_scope


def build_mcp_root_app(domain_apps: dict[str, object]):
    """Mount each registered domain sub-app at ``/mcp/<domain_key>`` directly."""
    subapps = list(domain_apps.values())
    routes = [
        _DomainMount(f'/mcp/{domain_key}', app=subapp)
        for domain_key, subapp in domain_apps.items()
    ]

    async def healthz(request):
        return JSONResponse({'status': 'ok'})

    routes.append(Route('/healthz', healthz, methods=['GET']))

    @asynccontextmanager
    async def lifespan(app):
        async with AsyncExitStack() as stack:
            for subapp in subapps:
                lifespan_context = getattr(getattr(subapp, 'router', None), 'lifespan_context', None)
                if lifespan_context is not None:
                    await stack.enter_async_context(lifespan_context(subapp))
            yield

    starlette_app = Starlette(routes=routes, lifespan=lifespan)
    starlette_app.router.redirect_slashes = False
    return ApiKeyAuthMiddleware(starlette_app)
