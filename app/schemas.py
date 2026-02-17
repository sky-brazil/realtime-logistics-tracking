"""Pydantic schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ShipmentIn(BaseModel):
    tracking_code: str = Field(min_length=3, max_length=80)
    customer_name: str = Field(min_length=2, max_length=150)
    origin: str = Field(min_length=2, max_length=150)
    destination: str = Field(min_length=2, max_length=150)
    sla_deadline: datetime
    initial_eta_hours: float = Field(gt=1, le=240, default=48)


class EventIn(BaseModel):
    status: str = Field(min_length=2, max_length=40)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    event_time: datetime


class TrackingOut(BaseModel):
    shipment_id: int
    tracking_code: str
    status: str
    eta_hours: float
    last_position: dict | None
    total_events: int
