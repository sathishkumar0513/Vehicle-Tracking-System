"""Route inventory guard for tenant isolation."""

from app.main import create_app


def _collect_routes(router, prefix=""):
    out = set()
    for route in getattr(router, "routes", []):
        if hasattr(route, "methods") and hasattr(route, "path"):
            for method in route.methods:
                out.add((method, prefix + route.path))
        elif hasattr(route, "router"):
            out |= _collect_routes(route.router, prefix)
        elif hasattr(route, "original_router"):
            context = getattr(route, "include_context", None)
            next_prefix = prefix
            if context is not None and getattr(context, "prefix", None):
                next_prefix = prefix + context.prefix
            out |= _collect_routes(route.original_router, next_prefix)
    return out


GLOBAL_OR_PLATFORM_ROUTES = {
    ('GET', '/api/v1/companies'),
    ('GET', '/api/v1/companies/{company_id}'),
    ('GET', '/api/v1/roles'),
    ('GET', '/api/v1/vehicle-categories'),
    ('GET', '/docs'),
    ('GET', '/docs/oauth2-redirect'),
    ('GET', '/health'),
    ('GET', '/openapi.json'),
    ('POST', '/api/v1/auth/login'),
    ('POST', '/api/v1/auth/logout'),
    ('POST', '/api/v1/auth/refresh'),
    ('POST', '/api/v1/companies'),
    ('POST', '/api/v1/companies/{company_id}/activate'),
    ('POST', '/api/v1/companies/{company_id}/deactivate'),
}



def test_global_routes_are_registered():
    app = create_app()
    actual = _collect_routes(app.router)
    # Routes not listed here are tenant-scoped by default.
    stale = GLOBAL_OR_PLATFORM_ROUTES - actual
    assert not stale, {"stale_global": sorted(stale)}
