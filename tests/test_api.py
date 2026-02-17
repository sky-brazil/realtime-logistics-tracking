from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import db
from app.main import app


def build_client(tmp_path) -> TestClient:
    database_url = f"sqlite:///{tmp_path}/test.db"
    db.reset_engine(database_url)
    db.init_db()
    return TestClient(app)


def create_shipment(client: TestClient, tracking_code: str, deadline_offset_hours: int) -> int:
    payload = {
        "tracking_code": tracking_code,
        "customer_name": "Acme",
        "origin": "Toronto",
        "destination": "New York",
        "sla_deadline": (datetime.now(timezone.utc) + timedelta(hours=deadline_offset_hours)).isoformat(),
        "initial_eta_hours": 36,
    }
    created = client.post("/shipments", json=payload)
    assert created.status_code == 201, created.text
    return created.json()["id"]


def test_tracking_event_updates_status_and_feed(tmp_path) -> None:
    with build_client(tmp_path) as client:
        shipment_id = create_shipment(client, "trk_001", 10)

        event = client.post(
            f"/shipments/{shipment_id}/events",
            json={
                "status": "in_transit",
                "latitude": 43.6532,
                "longitude": -79.3832,
                "event_time": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert event.status_code == 201, event.text

        tracking = client.get(f"/shipments/{shipment_id}/tracking")
        assert tracking.status_code == 200, tracking.text
        payload = tracking.json()
        assert payload["status"] == "in_transit"
        assert payload["eta_hours"] < 36
        assert payload["total_events"] == 1

        feed = client.get("/events/feed")
        assert feed.status_code == 200
        assert len(feed.json()["events"]) >= 1


def test_sla_alert_is_created_for_overdue_undelivered_shipment(tmp_path) -> None:
    with build_client(tmp_path) as client:
        shipment_id = create_shipment(client, "trk_002", -2)

        client.post(
            f"/shipments/{shipment_id}/events",
            json={
                "status": "in_transit",
                "latitude": 40.7128,
                "longitude": -74.0060,
                "event_time": datetime.now(timezone.utc).isoformat(),
            },
        )

        evaluated = client.post("/alerts/evaluate")
        assert evaluated.status_code == 200
        assert evaluated.json()["created_alerts"] == 1

        alerts = client.get("/alerts")
        assert alerts.status_code == 200
        assert len(alerts.json()["alerts"]) == 1


def test_delivered_shipment_does_not_generate_sla_alert(tmp_path) -> None:
    with build_client(tmp_path) as client:
        shipment_id = create_shipment(client, "trk_003", -1)

        delivered_event = client.post(
            f"/shipments/{shipment_id}/events",
            json={
                "status": "delivered",
                "latitude": 40.7306,
                "longitude": -73.9352,
                "event_time": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert delivered_event.status_code == 201

        evaluated = client.post("/alerts/evaluate")
        assert evaluated.status_code == 200
        assert evaluated.json()["created_alerts"] == 0
