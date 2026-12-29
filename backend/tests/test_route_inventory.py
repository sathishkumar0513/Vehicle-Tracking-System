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

TENANT_SCOPED_ROUTES = {
    ('DELETE', '/api/v1/alerts/rules/{rule_id}'),
    ('DELETE', '/api/v1/drivers/{driver_id}'),
    ('DELETE', '/api/v1/geofences/{geofence_id}'),
    ('DELETE', '/api/v1/reports/schedules/{schedule_id}'),
    ('DELETE', '/api/v1/users/{user_id}'),
    ('DELETE', '/api/v1/vehicles/{vehicle_id}'),
    ('GET', '/api/v1/alerts'),
    ('GET', '/api/v1/alerts/rules'),
    ('GET', '/api/v1/alerts/rules/{rule_id}'),
    ('GET', '/api/v1/alerts/{alert_id}'),
    ('GET', '/api/v1/alerts/{alert_id}/notifications'),
    ('GET', '/api/v1/auth/me'),
    ('GET', '/api/v1/company/settings'),
    ('GET', '/api/v1/devices'),
    ('GET', '/api/v1/devices/{device_id}'),
    ('GET', '/api/v1/devices/{device_id}/assignments'),
    ('GET', '/api/v1/devices/{device_id}/health'),
    ('GET', '/api/v1/drivers'),
    ('GET', '/api/v1/drivers/{driver_id}'),
    ('GET', '/api/v1/geofences'),
    ('GET', '/api/v1/geofences/events'),
    ('GET', '/api/v1/geofences/{geofence_id}'),
    ('GET', '/api/v1/health'),
    ('GET', '/api/v1/reports/daily'),
    ('GET', '/api/v1/reports/device-health'),
    ('GET', '/api/v1/reports/distance'),
    ('GET', '/api/v1/reports/exports'),
    ('GET', '/api/v1/reports/exports/{export_id}'),
    ('GET', '/api/v1/reports/exports/{export_id}/download'),
    ('GET', '/api/v1/reports/fleet-utilization'),
    ('GET', '/api/v1/reports/geofence'),
    ('GET', '/api/v1/reports/idle'),
    ('GET', '/api/v1/reports/offline-vehicles'),
    ('GET', '/api/v1/reports/overspeed'),
    ('GET', '/api/v1/reports/schedules'),
    ('GET', '/api/v1/reports/trips'),
    ('GET', '/api/v1/tracking/current'),
    ('GET', '/api/v1/tracking/positions'),
    ('GET', '/api/v1/tracking/route'),
    ('GET', '/api/v1/tracking/trips'),
    ('GET', '/api/v1/trips'),
    ('GET', '/api/v1/trips/{trip_id}'),
    ('GET', '/api/v1/users'),
    ('GET', '/api/v1/vehicles'),
    ('GET', '/api/v1/vehicles/{vehicle_id}'),
    ('HEAD', '/docs'),
    ('HEAD', '/docs/oauth2-redirect'),
    ('HEAD', '/openapi.json'),
    ('PATCH', '/api/v1/alerts/rules/{rule_id}'),
    ('PATCH', '/api/v1/companies/{company_id}'),
    ('PATCH', '/api/v1/company/settings'),
    ('PATCH', '/api/v1/devices/{device_id}'),
    ('PATCH', '/api/v1/drivers/{driver_id}'),
    ('PATCH', '/api/v1/geofences/{geofence_id}'),
    ('PATCH', '/api/v1/reports/schedules/{schedule_id}'),
    ('PATCH', '/api/v1/users/{user_id}'),
    ('PATCH', '/api/v1/vehicles/{vehicle_id}'),
    ('POST', '/api/v1/alerts/rules'),
    ('POST', '/api/v1/alerts/{alert_id}/acknowledge'),
    ('POST', '/api/v1/alerts/{alert_id}/resolve'),
    ('POST', '/api/v1/devices'),
    ('POST', '/api/v1/devices/{device_id}/assign'),
    ('POST', '/api/v1/devices/{device_id}/sync'),
    ('POST', '/api/v1/devices/{device_id}/unassign'),
    ('POST', '/api/v1/drivers'),
    ('POST', '/api/v1/geofences'),
    ('POST', '/api/v1/reports/export'),
    ('POST', '/api/v1/reports/exports/{export_id}/retry'),
    ('POST', '/api/v1/reports/schedules'),
    ('POST', '/api/v1/users/invite'),
    ('POST', '/api/v1/vehicles'),
}


def test_every_route_is_classified_for_tenant_isolation():
    app = create_app()
    actual = _collect_routes(app.router)
    classified = GLOBAL_OR_PLATFORM_ROUTES | TENANT_SCOPED_ROUTES
    assert actual == classified, {
        "unclassified": sorted(actual - classified),
        "stale": sorted(classified - actual),
    }
