"""Vehicle CCTV cameras, live streams, recordings, permissions and isolation tests."""

from __future__ import annotations

import uuid

import psycopg
import pytest

from app.services import cctv_relay
from tests.db_utils import app_connection, fetch_all, fetch_one, owner_dsn
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok


@pytest.fixture(autouse=True)
def relay_stub(monkeypatch):
    """Stub the MediaMTX relay so tests do not need a running relay server."""
    calls = {"ensure": [], "remove": [], "fetch": []}

    async def ensure(camera_id, source_url):
        calls["ensure"].append((camera_id, source_url))

    async def remove(camera_id):
        calls["remove"].append(camera_id)

    async def fetch(camera_id, resource, query):
        calls["fetch"].append((camera_id, resource, query))
        return 200, "application/vnd.apple.mpegurl", b"#EXTM3U\n#EXT-X-VERSION:3\n"

    monkeypatch.setattr(cctv_relay, "ensure_relay_path", ensure)
    monkeypatch.setattr(cctv_relay, "remove_relay_path", remove)
    monkeypatch.setattr(cctv_relay, "fetch_relay_resource", fetch)
    return calls


async def _company_admin(client, platform_admin, name="Cctv Co", email="admin@cctv.in"):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name=name, admin_email=email
    )
    session = await login_ok(client, email)
    return company, session


async def _invite_and_login(client, admin_token, email, role):
    password = "MemberPass123!"
    response = await client.post(
        "/api/v1/users/invite",
        json={"email": email, "role": role, "full_name": f"{role} User", "password": password},
        headers=bearer(admin_token),
    )
    assert response.status_code == 201, response.text
    return await login_ok(client, email, password)


def _camera_payload(vehicle_id: str, **overrides):
    payload = {
        "vehicle_id": vehicle_id,
        "name": "Front camera",
        "channel": 1,
        "position": "front",
        "stream_url": "rtsp://cctv.local/vehicle/1/front",
        "stream_protocol": "rtsp",
        "resolution": "1080p",
        "fps": 25,
    }
    payload.update(overrides)
    return payload


async def _create_camera(client, token, vehicle_id: str, **overrides):
    response = await client.post(
        "/api/v1/cctv/cameras", json=_camera_payload(vehicle_id, **overrides), headers=bearer(token)
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_camera_crud_live_stream_and_validation(client, platform_admin, relay_stub):
    _, session = await _company_admin(client, platform_admin)
    token = session["access_token"]
    headers = bearer(token)
    vehicle = await create_vehicle(client, token, registration_number="KA01CC0001", category="bus")

    created = await client.post(
        "/api/v1/cctv/cameras", json=_camera_payload(vehicle["id"]), headers=headers
    )
    assert created.status_code == 201, created.text
    camera = created.json()
    assert camera["vehicle_id"] == vehicle["id"]
    assert camera["registration_number"] == "KA01CC0001"
    assert camera["name"] == "Front camera"
    assert camera["channel"] == 1
    assert camera["position"] == "front"
    assert camera["status"] == "active"
    assert camera["stream_protocol"] == "rtsp"
    assert camera["fps"] == 25
    assert camera["recording_enabled"] is True
    camera_id = camera["id"]

    # Duplicate channel on the same vehicle is blocked.
    duplicate = await client.post(
        "/api/v1/cctv/cameras",
        json=_camera_payload(vehicle["id"], name="Second front", channel=1),
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "camera_channel_exists"

    # Invalid payloads fail validation.
    for bad in (
        _camera_payload(vehicle["id"], channel=0),
        _camera_payload(vehicle["id"], channel=65),
        _camera_payload(vehicle["id"], position="roof"),
        _camera_payload(vehicle["id"], status="broken"),
        _camera_payload(vehicle["id"], stream_protocol="ftp"),
        _camera_payload(vehicle["id"], fps=200),
        _camera_payload(vehicle["id"], name="   "),
        _camera_payload(vehicle["id"], stream_url="   "),
    ):
        response = await client.post("/api/v1/cctv/cameras", json=bad, headers=headers)
        assert response.status_code == 422, bad

    # Second camera on a free channel works, with normalized values.
    rear = await client.post(
        "/api/v1/cctv/cameras",
        json=_camera_payload(
            vehicle["id"],
            name="  Rear camera  ",
            channel=2,
            position="REAR",
            stream_protocol="HLS",
            stream_url=" https://cctv.local/vehicle/1/rear.m3u8 ",
        ),
        headers=headers,
    )
    assert rear.status_code == 201, rear.text
    assert rear.json()["name"] == "Rear camera"
    assert rear.json()["position"] == "rear"
    assert rear.json()["stream_protocol"] == "hls"
    assert rear.json()["stream_url"] == "https://cctv.local/vehicle/1/rear.m3u8"

    listed = await client.get("/api/v1/cctv/cameras", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 2
    assert [row["channel"] for row in listed.json()["items"]] == [1, 2]

    searched = await client.get("/api/v1/cctv/cameras?search=rear", headers=headers)
    assert [row["channel"] for row in searched.json()["items"]] == [2]

    by_vehicle = await client.get(
        f"/api/v1/cctv/cameras?vehicle_id={vehicle['id']}", headers=headers
    )
    assert by_vehicle.json()["total"] == 2

    by_status = await client.get("/api/v1/cctv/cameras?status=active", headers=headers)
    assert by_status.json()["total"] == 2
    bad_status = await client.get("/api/v1/cctv/cameras?status=exploded", headers=headers)
    assert bad_status.status_code == 400
    assert bad_status.json()["error"]["code"] == "invalid_status"

    detail = await client.get(f"/api/v1/cctv/cameras/{camera_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["name"] == "Front camera"

    live = await client.get(f"/api/v1/cctv/cameras/{camera_id}/live", headers=headers)
    assert live.status_code == 200, live.text
    live_body = live.json()
    assert live_body["available"] is True
    assert live_body["relayed"] is True
    assert live_body["stream_protocol"] == "hls"
    assert live_body["stream_url"].startswith("/api/v1/cctv/relay/")
    assert live_body["stream_url"].endswith("/index.m3u8")
    assert live_body["expires_in_seconds"] == cctv_relay.get_settings().cctv_live_token_ttl_seconds
    # The relay address and the raw RTSP camera URL must never reach the browser.
    assert "rtsp://" not in live.text
    assert "cctv.local" not in live.text
    assert "127.0.0.1:8888" not in live.text
    assert relay_stub["ensure"][-1] == (
        uuid.UUID(camera_id),
        "rtsp://cctv.local/vehicle/1/front",
    )

    patched = await client.patch(
        f"/api/v1/cctv/cameras/{camera_id}",
        json={
            "name": "Driver cabin camera",
            "position": "cabin",
            "resolution": None,
            "recording_enabled": False,
            "status": "faulty",
        },
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    updated = patched.json()
    assert updated["name"] == "Driver cabin camera"
    assert updated["position"] == "cabin"
    assert updated["resolution"] is None
    assert updated["recording_enabled"] is False
    assert updated["status"] == "faulty"

    # An inactive or faulty camera has no live stream.
    inactive_live = await client.get(f"/api/v1/cctv/cameras/{camera_id}/live", headers=headers)
    assert inactive_live.status_code == 409
    assert inactive_live.json()["error"]["code"] == "camera_inactive"

    # Channel conflict on update is blocked.
    conflict = await client.patch(
        f"/api/v1/cctv/cameras/{camera_id}", json={"channel": 2}, headers=headers
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "camera_channel_exists"

    missing = await client.get(
        "/api/v1/cctv/cameras/00000000-0000-0000-0000-000000000000", headers=headers
    )
    assert missing.status_code == 404

    archived = await client.delete(f"/api/v1/cctv/cameras/{camera_id}", headers=headers)
    assert archived.status_code == 204
    assert (await client.get(f"/api/v1/cctv/cameras/{camera_id}", headers=headers)).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/cctv/cameras/{camera_id}", json={"name": "Nope"}, headers=headers
        )
    ).status_code == 404

    # The freed channel can be reused after archive.
    recreated = await _create_camera(client, token, vehicle["id"], channel=1)
    assert recreated["id"] != camera_id

    actions = [
        row[0]
        for row in fetch_all(
            "SELECT action FROM audit_logs WHERE resource_type = 'cctv_camera' ORDER BY created_at"
        )
    ]
    assert actions.count("cctv_camera.create") == 3
    assert "cctv_camera.update" in actions
    assert "cctv_camera.archive" in actions


async def test_live_stream_relay_is_safe_per_vehicle(
    client, platform_admin, relay_stub, monkeypatch
):
    _, session = await _company_admin(client, platform_admin)
    token = session["access_token"]
    headers = bearer(token)
    vehicle_one = await create_vehicle(
        client, token, registration_number="KA01CC0101", category="bus"
    )
    vehicle_two = await create_vehicle(
        client, token, registration_number="KA01CC0102", category="bus"
    )
    camera_one = await _create_camera(client, token, vehicle_one["id"], channel=1)
    camera_two = await _create_camera(
        client,
        token,
        vehicle_two["id"],
        channel=1,
        stream_url="rtsp://cctv.local/vehicle/2/front",
    )
    direct = await _create_camera(
        client,
        token,
        vehicle_two["id"],
        channel=2,
        name="Rear HLS",
        stream_url="https://cctv.local/vehicle/2/rear.m3u8",
        stream_protocol="hls",
    )

    first = await client.get(f"/api/v1/cctv/cameras/{camera_one['id']}/live", headers=headers)
    second = await client.get(f"/api/v1/cctv/cameras/{camera_two['id']}/live", headers=headers)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    first_body = first.json()
    second_body = second.json()

    # Each vehicle gets its own signed backend link, not a relay or camera URL.
    assert first_body["stream_url"].startswith("/api/v1/cctv/relay/")
    assert second_body["stream_url"].startswith("/api/v1/cctv/relay/")
    assert first_body["stream_url"] != second_body["stream_url"]
    assert first_body["vehicle_id"] == vehicle_one["id"]
    assert second_body["vehicle_id"] == vehicle_two["id"]
    for response in (first, second):
        body = response.json()
        assert body["relayed"] is True
        assert body["stream_protocol"] == "hls"
        assert "rtsp://" not in response.text
        assert "cctv.local" not in response.text
    assert relay_stub["ensure"] == [
        (uuid.UUID(camera_one["id"]), "rtsp://cctv.local/vehicle/1/front"),
        (uuid.UUID(camera_two["id"]), "rtsp://cctv.local/vehicle/2/front"),
    ]

    # A camera with an existing browser-safe HLS URL is not relayed.
    direct_live = await client.get(f"/api/v1/cctv/cameras/{direct['id']}/live", headers=headers)
    assert direct_live.status_code == 200, direct_live.text
    assert direct_live.json()["relayed"] is False
    assert direct_live.json()["stream_protocol"] == "hls"
    assert direct_live.json()["stream_url"] == "https://cctv.local/vehicle/2/rear.m3u8"
    assert direct_live.json()["relayed"] is False
    assert direct_live.json()["expires_in_seconds"] is None
    assert len(relay_stub["ensure"]) == 2

    # An HLS URL with a password must use the relay and never reach the browser.
    secure = await _create_camera(
        client,
        token,
        vehicle_two["id"],
        channel=3,
        name="Cabin HLS",
        stream_protocol="hls",
        stream_url="https://camuser:hlssecret@cctv.local/vehicle/2/cabin.m3u8",
    )
    secure_live = await client.get(f"/api/v1/cctv/cameras/{secure['id']}/live", headers=headers)
    assert secure_live.status_code == 200, secure_live.text
    assert secure_live.json()["relayed"] is True
    assert "hlssecret" not in secure_live.text
    assert "cctv.local" not in secure_live.text
    assert len(relay_stub["ensure"]) == 3

    # The vehicle filter returns only that vehicle's cameras.
    listed = await client.get(
        f"/api/v1/cctv/cameras?vehicle_id={vehicle_one['id']}", headers=headers
    )
    assert [row["id"] for row in listed.json()["items"]] == [camera_one["id"]]

    # Relay outage returns a clear error and no stream URL.
    async def fail(camera_id, source_url):
        raise cctv_relay.RelayError("The live stream relay is not reachable.")

    monkeypatch.setattr(cctv_relay, "ensure_relay_path", fail)
    down = await client.get(f"/api/v1/cctv/cameras/{camera_one['id']}/live", headers=headers)
    assert down.status_code == 503
    assert down.json()["error"]["code"] == "relay_unavailable"
    assert "stream_url" not in down.text

    # Archiving a relayed camera removes its relay path.
    archived = await client.delete(f"/api/v1/cctv/cameras/{camera_two['id']}", headers=headers)
    assert archived.status_code == 204
    assert uuid.UUID(camera_two["id"]) in relay_stub["remove"]


async def test_relay_live_link_is_short_lived_and_proxy_checks_access(
    client, platform_admin, relay_stub, monkeypatch
):
    company, session = await _company_admin(client, platform_admin)
    token = session["access_token"]
    headers = bearer(token)
    user_id = uuid.UUID(session["user"]["id"])
    tenant_id = uuid.UUID(company["id"])
    vehicle = await create_vehicle(client, token, registration_number="KA01CC0105")
    camera = await _create_camera(
        client, token, vehicle["id"], stream_url="rtsp://cam:s3cret@cctv.local/vehicle/5/front"
    )

    live = await client.get(f"/api/v1/cctv/cameras/{camera['id']}/live", headers=headers)
    assert live.status_code == 200, live.text
    live_path = live.json()["stream_url"]
    assert live_path.startswith("/api/v1/cctv/relay/")
    assert live_path.endswith("/index.m3u8")
    assert "s3cret" not in live.text
    assert "cctv.local" not in live.text
    token_part = live_path.split("/relay/")[1].split("/")[0]

    # Playlist and segment requests work without a bearer token while the link is valid.
    playlist = await client.get(live_path)
    assert playlist.status_code == 200, playlist.text
    assert playlist.headers["content-type"].startswith("application/vnd.apple.mpegurl")
    assert playlist.headers["cache-control"] == "no-store"
    segment = await client.get(live_path.replace("index.m3u8", "seg0.mp4?_HLS_msn=1"))
    assert segment.status_code == 200, segment.text
    assert relay_stub["fetch"][-2:] == [
        (uuid.UUID(camera["id"]), "index.m3u8", ""),
        (uuid.UUID(camera["id"]), "seg0.mp4", "_HLS_msn=1"),
    ]

    # A tampered or garbage link is refused.
    tampered = token_part[:-1] + ("A" if token_part[-1] != "A" else "B")
    for bad in (
        f"/api/v1/cctv/relay/{tampered}/index.m3u8",
        "/api/v1/cctv/relay/not-a-token/index.m3u8",
    ):
        denied = await client.get(bad)
        assert denied.status_code == 403, bad
        assert denied.json()["error"]["code"] == "live_link_invalid"

    # An expired link is refused.
    expired = cctv_relay.create_live_token(
        camera_id=uuid.UUID(camera["id"]),
        tenant_id=tenant_id,
        user_id=user_id,
        ttl_seconds=-5,
    )
    expired_response = await client.get(f"/api/v1/cctv/relay/{expired}/index.m3u8")
    assert expired_response.status_code == 403
    assert expired_response.json()["error"]["code"] == "live_link_invalid"

    # A link signed for another tenant cannot open the camera.
    wrong_tenant = cctv_relay.create_live_token(
        camera_id=uuid.UUID(camera["id"]), tenant_id=uuid.uuid4(), user_id=user_id
    )
    assert (
        await client.get(f"/api/v1/cctv/relay/{wrong_tenant}/index.m3u8")
    ).status_code == 404

    # Path tricks and bad query strings are rejected.
    traversal = await client.get(f"/api/v1/cctv/relay/{token_part}/..%2Fv3%2Fconfig")
    assert traversal.status_code in (400, 404)
    bad_query = await client.get(f"/api/v1/cctv/relay/{token_part}/index.m3u8?x=;")
    assert bad_query.status_code == 400
    assert cctv_relay.is_valid_resource("../secret") is False
    assert cctv_relay.is_valid_resource("index.m3u8") is True

    # The link stops working when the camera is set inactive.
    patched = await client.patch(
        f"/api/v1/cctv/cameras/{camera['id']}", json={"status": "inactive"}, headers=headers
    )
    assert patched.status_code == 200, patched.text
    stopped = await client.get(live_path)
    assert stopped.status_code == 409
    assert stopped.json()["error"]["code"] == "camera_inactive"

    # The link also stops working when the camera is archived.
    reactivated = await client.patch(
        f"/api/v1/cctv/cameras/{camera['id']}", json={"status": "active"}, headers=headers
    )
    assert reactivated.status_code == 200
    fresh = await client.get(f"/api/v1/cctv/cameras/{camera['id']}/live", headers=headers)
    assert fresh.status_code == 200, fresh.text
    archived = await client.delete(f"/api/v1/cctv/cameras/{camera['id']}", headers=headers)
    assert archived.status_code == 204
    gone = await client.get(fresh.json()["stream_url"])
    assert gone.status_code == 404

    # A relay outage returns a clear error and no video.
    vehicle_two = await create_vehicle(client, token, registration_number="KA01CC0106")
    camera_two = await _create_camera(client, token, vehicle_two["id"])
    live_two = await client.get(f"/api/v1/cctv/cameras/{camera_two['id']}/live", headers=headers)
    assert live_two.status_code == 200, live_two.text

    async def down(camera_id, resource, query):
        raise cctv_relay.RelayError("The live stream relay is not reachable.")

    monkeypatch.setattr(cctv_relay, "fetch_relay_resource", down)
    failed = await client.get(live_two.json()["stream_url"])
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "relay_unavailable"

    # WebRTC live view is not supported anymore.
    webrtc = await _create_camera(
        client,
        token,
        vehicle_two["id"],
        channel=2,
        name="WebRTC camera",
        stream_url="https://cctv.local/whep/cam",
        stream_protocol="webrtc",
    )
    unsupported = await client.get(f"/api/v1/cctv/cameras/{webrtc['id']}/live", headers=headers)
    assert unsupported.status_code == 409
    assert unsupported.json()["error"]["code"] == "live_unsupported"


async def test_camera_reads_mask_stream_url_password(client, platform_admin):
    _, session = await _company_admin(client, platform_admin)
    token = session["access_token"]
    headers = bearer(token)
    vehicle = await create_vehicle(client, token, registration_number="KA01CC0107")
    raw_url = "rtsp://camuser:s3cret@cctv.local/vehicle/7/front"
    masked_url = "rtsp://camuser:***@cctv.local/vehicle/7/front"
    camera_id = None

    created = await client.post(
        "/api/v1/cctv/cameras",
        json=_camera_payload(vehicle["id"], stream_url=raw_url),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    assert "s3cret" not in created.text
    camera = created.json()
    camera_id = uuid.UUID(camera["id"])
    assert camera["stream_url"] == masked_url

    detail = await client.get(f"/api/v1/cctv/cameras/{camera['id']}", headers=headers)
    assert detail.json()["stream_url"] == masked_url
    assert "s3cret" not in detail.text
    listed = await client.get("/api/v1/cctv/cameras", headers=headers)
    assert listed.json()["items"][0]["stream_url"] == masked_url
    assert "s3cret" not in listed.text

    # The real URL stays in the database.
    assert (
        fetch_one("SELECT stream_url FROM cctv_cameras WHERE id = %s", (camera_id,))
        == (raw_url,)
    )

    # Saving the edit form with the masked URL keeps the saved real URL.
    patched = await client.patch(
        f"/api/v1/cctv/cameras/{camera['id']}",
        json={"name": "Renamed", "stream_url": masked_url},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Renamed"
    assert patched.json()["stream_url"] == masked_url
    assert (
        fetch_one("SELECT stream_url FROM cctv_cameras WHERE id = %s", (camera_id,))
        == (raw_url,)
    )

    # A real new URL replaces it and is still masked in the response.
    new_url = "rtsp://camuser:newpass@cctv.local/vehicle/7/front"
    updated = await client.patch(
        f"/api/v1/cctv/cameras/{camera['id']}", json={"stream_url": new_url}, headers=headers
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["stream_url"] == masked_url
    assert "newpass" not in updated.text
    assert (
        fetch_one("SELECT stream_url FROM cctv_cameras WHERE id = %s", (camera_id,))
        == (new_url,)
    )

    # Audit snapshots hide the password too.
    audit_rows = fetch_all(
        "SELECT before, after FROM audit_logs WHERE resource_type = 'cctv_camera'"
    )
    for before, after in audit_rows:
        text = str(before) + str(after)
        assert "s3cret" not in text
        assert "newpass" not in text


async def test_recording_lifecycle_and_playback(client, platform_admin):
    _, session = await _company_admin(client, platform_admin)
    token = session["access_token"]
    headers = bearer(token)
    vehicle = await create_vehicle(client, token, registration_number="KA01CC0002", category="bus")
    camera = await _create_camera(client, token, vehicle["id"])

    created = await client.post(
        "/api/v1/cctv/recordings",
        json={
            "camera_id": camera["id"],
            "started_at": "2026-12-30T10:00:00Z",
            "ended_at": "2026-12-30T10:05:00Z",
            "file_size_bytes": 1048576,
            "storage_path": "exports/cctv/clip-1.mp4",
            "playback_url": "https://cctv.local/play/clip-1.mp4",
            "format": "MP4",
            "trigger": "EVENT",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    recording = created.json()
    assert recording["camera_id"] == camera["id"]
    assert recording["camera_name"] == "Front camera"
    assert recording["vehicle_id"] == vehicle["id"]
    assert recording["registration_number"] == "KA01CC0002"
    assert recording["duration_seconds"] == 300
    assert recording["file_size_bytes"] == 1048576
    assert recording["format"] == "mp4"
    assert recording["trigger"] == "event"
    assert recording["status"] == "available"
    recording_id = recording["id"]

    # A recording without an end time has no duration yet.
    open_clip = await client.post(
        "/api/v1/cctv/recordings",
        json={"camera_id": camera["id"], "started_at": "2026-12-30T11:00:00Z"},
        headers=headers,
    )
    assert open_clip.status_code == 201, open_clip.text
    assert open_clip.json()["ended_at"] is None
    assert open_clip.json()["duration_seconds"] is None

    # Validation failures.
    for bad in (
        {"camera_id": camera["id"], "started_at": "2026-12-30T10:05:00Z", "ended_at": "2026-12-30T10:00:00Z"},
        {"camera_id": camera["id"], "started_at": "2026-12-30T10:00:00Z", "format": "avi"},
        {"camera_id": camera["id"], "started_at": "2026-12-30T10:00:00Z", "trigger": "magic"},
        {"camera_id": camera["id"], "started_at": "2026-12-30T10:00:00Z", "status": "corrupt"},
        {"camera_id": camera["id"], "started_at": "2026-12-30T10:00:00Z", "file_size_bytes": -1},
        {"started_at": "2026-12-30T10:00:00Z"},
    ):
        response = await client.post("/api/v1/cctv/recordings", json=bad, headers=headers)
        assert response.status_code == 422, bad

    missing_camera = await client.post(
        "/api/v1/cctv/recordings",
        json={
            "camera_id": "00000000-0000-0000-0000-000000000000",
            "started_at": "2026-12-30T10:00:00Z",
        },
        headers=headers,
    )
    assert missing_camera.status_code == 404

    # Inactive cameras cannot receive new recordings.
    await client.patch(
        f"/api/v1/cctv/cameras/{camera['id']}", json={"status": "inactive"}, headers=headers
    )
    camera_inactive = await client.post(
        "/api/v1/cctv/recordings",
        json={"camera_id": camera["id"], "started_at": "2026-12-30T12:00:00Z"},
        headers=headers,
    )
    assert camera_inactive.status_code == 409
    assert camera_inactive.json()["error"]["code"] == "camera_inactive"
    await client.patch(
        f"/api/v1/cctv/cameras/{camera['id']}", json={"status": "active"}, headers=headers
    )

    # A failed recording with no file cannot be played.
    failed = await client.post(
        "/api/v1/cctv/recordings",
        json={
            "camera_id": camera["id"],
            "started_at": "2026-12-30T09:00:00Z",
            "status": "failed",
        },
        headers=headers,
    )
    assert failed.status_code == 201, failed.text
    failed_id = failed.json()["id"]
    failed_playback = await client.get(
        f"/api/v1/cctv/recordings/{failed_id}/playback", headers=headers
    )
    assert failed_playback.status_code == 409
    assert failed_playback.json()["error"]["code"] == "playback_unavailable"

    listed = await client.get("/api/v1/cctv/recordings", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 3
    # Newest started_at first.
    assert [row["id"] for row in listed.json()["items"]][0] == open_clip.json()["id"]

    by_camera = await client.get(
        f"/api/v1/cctv/recordings?camera_id={camera['id']}", headers=headers
    )
    assert by_camera.json()["total"] == 3

    by_status = await client.get("/api/v1/cctv/recordings?status=failed", headers=headers)
    assert [row["id"] for row in by_status.json()["items"]] == [failed_id]

    bad_status = await client.get("/api/v1/cctv/recordings?status=lost", headers=headers)
    assert bad_status.status_code == 400
    assert bad_status.json()["error"]["code"] == "invalid_status"

    in_range = await client.get(
        "/api/v1/cctv/recordings",
        params={"from": "2026-12-30T10:00:00Z", "to": "2026-12-30T10:30:00Z"},
        headers=headers,
    )
    assert [row["id"] for row in in_range.json()["items"]] == [recording_id]

    bad_range = await client.get(
        "/api/v1/cctv/recordings",
        params={"from": "2026-12-30T11:00:00Z", "to": "2026-12-30T10:00:00Z"},
        headers=headers,
    )
    assert bad_range.status_code == 400
    assert bad_range.json()["error"]["code"] == "invalid_time_range"

    detail = await client.get(f"/api/v1/cctv/recordings/{recording_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["storage_path"] == "exports/cctv/clip-1.mp4"

    playback = await client.get(
        f"/api/v1/cctv/recordings/{recording_id}/playback", headers=headers
    )
    assert playback.status_code == 200, playback.text
    assert playback.json()["playback_url"] == "https://cctv.local/play/clip-1.mp4"
    assert playback.json()["available"] is True

    deleted = await client.delete(
        f"/api/v1/cctv/recordings/{recording_id}", headers=headers
    )
    assert deleted.status_code == 204
    assert (
        await client.get(f"/api/v1/cctv/recordings/{recording_id}", headers=headers)
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/cctv/recordings/{recording_id}", headers=headers)
    ).status_code == 404

    actions = [
        row[0]
        for row in fetch_all(
            "SELECT action FROM audit_logs WHERE resource_type = 'cctv_recording' ORDER BY created_at"
        )
    ]
    assert actions.count("cctv_recording.create") == 3
    assert "cctv_recording.delete" in actions


async def test_cctv_permissions_matrix(client, platform_admin):
    _, session = await _company_admin(client, platform_admin)
    admin_token = session["access_token"]
    headers = bearer(admin_token)
    vehicle = await create_vehicle(client, admin_token, registration_number="KA01CC0003")
    camera = await _create_camera(client, admin_token, vehicle["id"])
    recording = await client.post(
        "/api/v1/cctv/recordings",
        json={
            "camera_id": camera["id"],
            "started_at": "2026-12-30T10:00:00Z",
            "playback_url": "https://cctv.local/play/clip-2.mp4",
        },
        headers=headers,
    )
    assert recording.status_code == 201, recording.text
    recording_id = recording.json()["id"]

    viewer = await _invite_and_login(client, admin_token, "viewer@cctv.in", "viewer")
    viewer_headers = bearer(viewer["access_token"])
    assert (await client.get("/api/v1/cctv/cameras", headers=viewer_headers)).status_code == 200
    assert (
        await client.get(f"/api/v1/cctv/cameras/{camera['id']}", headers=viewer_headers)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/cctv/cameras/{camera['id']}/live", headers=viewer_headers)
    ).status_code == 200
    assert (
        await client.get("/api/v1/cctv/recordings", headers=viewer_headers)
    ).status_code == 200
    assert (
        await client.get(
            f"/api/v1/cctv/recordings/{recording_id}/playback", headers=viewer_headers
        )
    ).status_code == 200
    assert (
        await client.post(
            "/api/v1/cctv/cameras", json=_camera_payload(vehicle["id"], channel=5), headers=viewer_headers
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/cctv/cameras/{camera['id']}", json={"name": "Nope"}, headers=viewer_headers
        )
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/cctv/cameras/{camera['id']}", headers=viewer_headers)
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/cctv/recordings",
            json={"camera_id": camera["id"], "started_at": "2026-12-30T10:00:00Z"},
            headers=viewer_headers,
        )
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/cctv/recordings/{recording_id}", headers=viewer_headers)
    ).status_code == 403

    dispatcher = await _invite_and_login(client, admin_token, "dispatcher@cctv.in", "dispatcher")
    dispatcher_headers = bearer(dispatcher["access_token"])
    assert (
        await client.get("/api/v1/cctv/cameras", headers=dispatcher_headers)
    ).status_code == 200
    assert (
        await client.post(
            "/api/v1/cctv/cameras",
            json=_camera_payload(vehicle["id"], channel=6),
            headers=dispatcher_headers,
        )
    ).status_code == 403

    manager = await _invite_and_login(client, admin_token, "manager@cctv.in", "fleet_manager")
    manager_headers = bearer(manager["access_token"])
    manager_camera = await client.post(
        "/api/v1/cctv/cameras",
        json=_camera_payload(vehicle["id"], channel=7),
        headers=manager_headers,
    )
    assert manager_camera.status_code == 201, manager_camera.text
    manager_recording = await client.post(
        "/api/v1/cctv/recordings",
        json={"camera_id": manager_camera.json()["id"], "started_at": "2026-12-30T10:00:00Z"},
        headers=manager_headers,
    )
    assert manager_recording.status_code == 201, manager_recording.text
    assert (
        await client.delete(
            f"/api/v1/cctv/recordings/{manager_recording.json()['id']}", headers=manager_headers
        )
    ).status_code == 204
    assert (
        await client.delete(
            f"/api/v1/cctv/cameras/{manager_camera.json()['id']}", headers=manager_headers
        )
    ).status_code == 204


async def test_cctv_cross_tenant_isolation_and_rls(client, platform_admin):
    company_a, session_a = await _company_admin(
        client, platform_admin, name="CCTV A", email="a@cctv.in"
    )
    company_b, session_b = await _company_admin(
        client, platform_admin, name="CCTV B", email="b@cctv.in"
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])
    a_id = uuid.UUID(company_a["id"])
    user_a_id = uuid.UUID(session_a["user"]["id"])

    vehicle_a = await create_vehicle(
        client, session_a["access_token"], registration_number="KA01AA1001"
    )
    vehicle_b = await create_vehicle(
        client, session_b["access_token"], registration_number="KA01BB1001"
    )
    camera_a = await _create_camera(client, session_a["access_token"], vehicle_a["id"])
    camera_b = await _create_camera(client, session_b["access_token"], vehicle_b["id"])

    recording_a = await client.post(
        "/api/v1/cctv/recordings",
        json={
            "camera_id": camera_a["id"],
            "started_at": "2026-12-30T10:00:00Z",
            "playback_url": "https://cctv.local/play/a.mp4",
        },
        headers=headers_a,
    )
    assert recording_a.status_code == 201, recording_a.text
    recording_a_id = recording_a.json()["id"]

    list_a = await client.get("/api/v1/cctv/cameras", headers=headers_a)
    list_b = await client.get("/api/v1/cctv/cameras", headers=headers_b)
    assert [row["id"] for row in list_a.json()["items"]] == [camera_a["id"]]
    assert [row["id"] for row in list_b.json()["items"]] == [camera_b["id"]]

    # Tenant B cannot see or change tenant A's camera.
    assert (
        await client.get(f"/api/v1/cctv/cameras/{camera_a['id']}", headers=headers_b)
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/cctv/cameras/{camera_a['id']}",
            json={"name": "Hijack"},
            headers=headers_b,
        )
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/cctv/cameras/{camera_a['id']}", headers=headers_b)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/cctv/cameras/{camera_a['id']}/live", headers=headers_b)
    ).status_code == 404

    # Tenant B cannot attach a camera to tenant A's vehicle or use A's camera.
    cross_camera = await client.post(
        "/api/v1/cctv/cameras",
        json=_camera_payload(vehicle_a["id"], channel=9),
        headers=headers_b,
    )
    assert cross_camera.status_code == 404
    assert (
        await client.post(
            "/api/v1/cctv/recordings",
            json={"camera_id": camera_a["id"], "started_at": "2026-12-30T10:00:00Z"},
            headers=headers_b,
        )
    ).status_code == 404

    # Recordings are tenant scoped too.
    recordings_b = await client.get("/api/v1/cctv/recordings", headers=headers_b)
    assert recordings_b.status_code == 200
    assert recordings_b.json()["total"] == 0
    assert (
        await client.get(f"/api/v1/cctv/recordings/{recording_a_id}", headers=headers_b)
    ).status_code == 404
    assert (
        await client.get(
            f"/api/v1/cctv/recordings/{recording_a_id}/playback", headers=headers_b
        )
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/cctv/recordings/{recording_a_id}", headers=headers_b)
    ).status_code == 404

    # Tenant A's data is unchanged.
    check = await client.get(f"/api/v1/cctv/cameras/{camera_a['id']}", headers=headers_a)
    assert check.status_code == 200
    assert check.json()["name"] == "Front camera"
    assert fetch_one(
        "SELECT count(*) FROM cctv_recordings WHERE id = %s", (uuid.UUID(recording_a_id),)
    ) == (1,)

    # Database-level RLS check.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        cameras = [row[0] for row in conn.execute("SELECT id FROM cctv_cameras").fetchall()]
        assert cameras == [uuid.UUID(camera_a["id"])]
        recordings = [
            row[0] for row in conn.execute("SELECT id FROM cctv_recordings").fetchall()
        ]
        assert recordings == [uuid.UUID(recording_a_id)]
        # Cross-tenant writes affect zero rows.
        updated = conn.execute(
            "UPDATE cctv_cameras SET status = 'faulty' WHERE id = %s",
            (uuid.UUID(camera_b["id"]),),
        )
        assert updated.rowcount == 0

    # No context sees nothing.
    with app_connection() as conn:
        for table in ("cctv_cameras", "cctv_recordings"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table

    # Tenant A cannot insert a row for tenant B.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO cctv_cameras (tenant_id, vehicle_id, name, channel, stream_url) "
                "VALUES (%s, %s, 'Evil', 3, 'rtsp://evil')",
                (uuid.UUID(company_b["id"]), uuid.UUID(vehicle_b["id"])),
            )
