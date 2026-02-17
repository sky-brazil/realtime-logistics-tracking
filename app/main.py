"""FastAPI app for logistics shipment tracking."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db, init_db
from .models import Shipment, SlaAlert, TrackingEvent
from .schemas import EventIn, ShipmentIn, TrackingOut


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Realtime Logistics Tracking API",
    description="Shipment tracking with event feed, ETA updates, and SLA alerts.",
    version="0.1.0",
    lifespan=lifespan,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _calculate_eta(current_eta: float, status_value: str) -> float:
    status = status_value.lower()
    if status in {"picked_up", "in_transit"}:
        return max(1.0, round(current_eta - 6.0, 1))
    if status in {"out_for_delivery"}:
        return max(0.5, round(current_eta - 12.0, 1))
    if status in {"delivered"}:
        return 0.0
    return current_eta


@app.get("/health")
def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/shipments", status_code=status.HTTP_201_CREATED)
def create_shipment(payload: ShipmentIn, db: Session = Depends(get_db)) -> dict:
    existing = db.scalar(select(Shipment).where(Shipment.tracking_code == payload.tracking_code))
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Tracking code already exists.")

    shipment = Shipment(
        tracking_code=payload.tracking_code.strip().upper(),
        customer_name=payload.customer_name.strip(),
        origin=payload.origin.strip(),
        destination=payload.destination.strip(),
        status="created",
        sla_deadline=payload.sla_deadline,
        eta_hours=payload.initial_eta_hours,
    )
    db.add(shipment)
    db.commit()
    db.refresh(shipment)
    return {"id": shipment.id, "tracking_code": shipment.tracking_code}


@app.post("/shipments/{shipment_id}/events", status_code=status.HTTP_201_CREATED)
def add_tracking_event(
    shipment_id: int,
    payload: EventIn,
    db: Session = Depends(get_db),
) -> dict:
    shipment = db.get(Shipment, shipment_id)
    if not shipment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment not found.")

    event = TrackingEvent(
        shipment_id=shipment_id,
        status=payload.status.lower(),
        latitude=payload.latitude,
        longitude=payload.longitude,
        event_time=payload.event_time,
    )
    db.add(event)

    shipment.status = payload.status.lower()
    shipment.eta_hours = _calculate_eta(shipment.eta_hours, payload.status)
    if shipment.status == "delivered":
        shipment.delivered_at = payload.event_time

    db.commit()
    db.refresh(event)
    return {"event_id": event.id}


@app.get("/shipments/{shipment_id}/tracking", response_model=TrackingOut)
def shipment_tracking(shipment_id: int, db: Session = Depends(get_db)) -> TrackingOut:
    shipment = db.get(Shipment, shipment_id)
    if not shipment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shipment not found.")

    events = list(
        db.scalars(
            select(TrackingEvent)
            .where(TrackingEvent.shipment_id == shipment_id)
            .order_by(TrackingEvent.event_time.desc())
        ).all()
    )
    last_event = events[0] if events else None

    return TrackingOut(
        shipment_id=shipment.id,
        tracking_code=shipment.tracking_code,
        status=shipment.status,
        eta_hours=shipment.eta_hours,
        last_position=(
            {
                "latitude": last_event.latitude,
                "longitude": last_event.longitude,
                "event_time": last_event.event_time.isoformat(),
            }
            if last_event
            else None
        ),
        total_events=len(events),
    )


@app.get("/shipments/live")
def live_shipments(db: Session = Depends(get_db)) -> dict[str, list[dict]]:
    rows = list(db.scalars(select(Shipment).order_by(Shipment.created_at.desc())).all())
    return {
        "shipments": [
            {
                "id": row.id,
                "tracking_code": row.tracking_code,
                "status": row.status,
                "eta_hours": row.eta_hours,
            }
            for row in rows
        ]
    }


@app.post("/alerts/evaluate")
def evaluate_sla_alerts(db: Session = Depends(get_db)) -> dict[str, int]:
    now = utc_now()
    shipments = list(db.scalars(select(Shipment)).all())
    created = 0

    for shipment in shipments:
        if shipment.status == "delivered":
            continue
        if as_utc(shipment.sla_deadline) > now:
            continue

        existing = db.scalar(
            select(SlaAlert).where(
                SlaAlert.shipment_id == shipment.id,
                SlaAlert.alert_type == "sla_breach",
            )
        )
        if existing:
            continue

        db.add(
            SlaAlert(
                shipment_id=shipment.id,
                alert_type="sla_breach",
                message=f"Shipment {shipment.tracking_code} exceeded SLA deadline.",
            )
        )
        created += 1

    db.commit()
    return {"created_alerts": created}


@app.get("/alerts")
def list_alerts(db: Session = Depends(get_db)) -> dict[str, list[dict]]:
    rows = list(db.scalars(select(SlaAlert).order_by(SlaAlert.id.desc())).all())
    return {
        "alerts": [
            {
                "id": row.id,
                "shipment_id": row.shipment_id,
                "alert_type": row.alert_type,
                "message": row.message,
            }
            for row in rows
        ]
    }


@app.get("/events/feed")
def events_feed(limit: int = 20, db: Session = Depends(get_db)) -> dict[str, list[dict]]:
    rows = list(
        db.scalars(select(TrackingEvent).order_by(TrackingEvent.event_time.desc()).limit(limit)).all()
    )
    return {
        "events": [
            {
                "shipment_id": row.shipment_id,
                "status": row.status,
                "latitude": row.latitude,
                "longitude": row.longitude,
                "event_time": row.event_time.isoformat(),
            }
            for row in rows
        ]
    }


@app.post("/reset")
def reset_data(db: Session = Depends(get_db)) -> dict[str, int]:
    deleted_alerts = db.query(SlaAlert).delete()
    deleted_events = db.query(TrackingEvent).delete()
    deleted_shipments = db.query(Shipment).delete()
    db.commit()
    return {
        "deleted_shipments": int(deleted_shipments),
        "deleted_events": int(deleted_events),
        "deleted_alerts": int(deleted_alerts),
    }
