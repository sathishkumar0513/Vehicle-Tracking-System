"""Remove the browser test data created during geofence UI checks.

Targets only these known test records in the dev database:
- geofences "Browser Circle" and "Browser Polygon"
- vehicle KA01BROWSER1 and GPS device IMEI 990000000000001
- alert rules "Browser entry" and "Browser exit"
- their positions, trips, alerts, notifications, states and audit rows

Usage (from the project root or backend directory):
    backend/.venv/Scripts/python backend/scripts/cleanup_browser_test_data.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import Settings  # noqa: E402

VEHICLE_REGISTRATION = "KA01BROWSER1"
DEVICE_IMEI = "990000000000001"
GEOFENCE_NAMES = ("Browser Circle", "Browser Polygon")
RULE_NAMES = ("Browser entry", "Browser exit")


def _owner_dsn() -> str:
    settings = Settings()
    return settings.database_url_migrations.replace("postgresql+psycopg://", "postgresql://", 1)


def _ids(cur: psycopg.Cursor, sql: str, params: tuple) -> list:
    return [row[0] for row in cur.execute(sql, params).fetchall()]


def main() -> int:
    with psycopg.connect(_owner_dsn()) as conn:
        cur = conn.cursor()
        vehicle_ids = _ids(
            cur,
            "SELECT id FROM vehicles WHERE registration_number = %s",
            (VEHICLE_REGISTRATION,),
        )
        device_ids = _ids(
            cur,
            "SELECT id FROM gps_devices WHERE imei = %s",
            (DEVICE_IMEI,),
        )
        geofence_ids = _ids(
            cur,
            "SELECT id FROM geofences WHERE name = ANY(%s)",
            (list(GEOFENCE_NAMES),),
        )
        rule_ids = _ids(
            cur,
            "SELECT id FROM alert_rules WHERE name = ANY(%s)",
            (list(RULE_NAMES),),
        )
        geofence_id_text = [str(item) for item in geofence_ids]

        alert_ids = _ids(
            cur,
            "SELECT id FROM alerts WHERE vehicle_id = ANY(%s) OR device_id = ANY(%s) "
            "OR rule_id = ANY(%s) OR details->>'geofence_id' = ANY(%s)",
            (vehicle_ids, device_ids, rule_ids, geofence_id_text),
        )
        notification_ids = _ids(
            cur,
            "SELECT id FROM notifications WHERE alert_id = ANY(%s)",
            (alert_ids,),
        )
        trip_ids = _ids(
            cur,
            "SELECT id FROM trips WHERE vehicle_id = ANY(%s) OR device_id = ANY(%s)",
            (vehicle_ids, device_ids),
        )

        deleted: dict[str, int] = {}

        def run(table: str, sql: str, params: tuple) -> None:
            deleted[table] = cur.execute(sql, params).rowcount

        run(
            "notification_delivery_logs",
            "DELETE FROM notification_delivery_logs WHERE notification_id = ANY(%s)",
            (notification_ids,),
        )
        run("notifications", "DELETE FROM notifications WHERE id = ANY(%s)", (notification_ids,))
        run("alerts", "DELETE FROM alerts WHERE id = ANY(%s)", (alert_ids,))
        run("trip_events", "DELETE FROM trip_events WHERE trip_id = ANY(%s)", (trip_ids,))
        run("trip_points", "DELETE FROM trip_points WHERE trip_id = ANY(%s)", (trip_ids,))
        run("trips", "DELETE FROM trips WHERE id = ANY(%s)", (trip_ids,))
        run(
            "current_positions",
            "DELETE FROM current_positions WHERE vehicle_id = ANY(%s) OR device_id = ANY(%s)",
            (vehicle_ids, device_ids),
        )
        run(
            "positions",
            "DELETE FROM positions WHERE vehicle_id = ANY(%s) OR device_id = ANY(%s)",
            (vehicle_ids, device_ids),
        )
        run("device_health", "DELETE FROM device_health WHERE device_id = ANY(%s)", (device_ids,))
        run(
            "device_assignments",
            "DELETE FROM device_assignments WHERE vehicle_id = ANY(%s) OR device_id = ANY(%s)",
            (vehicle_ids, device_ids),
        )
        run(
            "geofence_states",
            "DELETE FROM geofence_states WHERE vehicle_id = ANY(%s) OR geofence_id = ANY(%s)",
            (vehicle_ids, geofence_ids),
        )
        run(
            "alert_rule_geofences",
            "DELETE FROM alert_rule_geofences WHERE rule_id = ANY(%s) OR geofence_id = ANY(%s)",
            (rule_ids, geofence_ids),
        )
        run("alert_rules", "DELETE FROM alert_rules WHERE id = ANY(%s)", (rule_ids,))
        run("geofences", "DELETE FROM geofences WHERE id = ANY(%s)", (geofence_ids,))
        run("vehicles", "DELETE FROM vehicles WHERE id = ANY(%s)", (vehicle_ids,))
        run("gps_devices", "DELETE FROM gps_devices WHERE id = ANY(%s)", (device_ids,))
        resource_ids = [
            str(item)
            for item in (*vehicle_ids, *device_ids, *geofence_ids, *rule_ids)
        ]
        run("audit_logs", "DELETE FROM audit_logs WHERE resource_id = ANY(%s)", (resource_ids,))
        conn.commit()

    print("Browser test data cleanup complete:")
    for table, count in deleted.items():
        print(f"  {table}: {count} row(s) deleted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
