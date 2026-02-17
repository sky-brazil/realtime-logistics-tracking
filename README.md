# 08 - Realtime Logistics Tracking (MVP API)

This project provides shipment visibility and SLA operations capabilities.

## Delivered capabilities

- shipment registration with SLA deadlines
- tracking event ingestion (status + coordinates + timestamp)
- live shipment list and event feed endpoints
- ETA recalculation based on operational status updates
- SLA breach alert generation for overdue undelivered shipments

## Business positioning

1. **Starter** - internal shipment visibility and live feed
2. **Growth** - ETA logic + SLA alerting for operations teams
3. **Enterprise** - custom integrations and predictive analytics

## API highlights

- `POST /shipments`
- `POST /shipments/{shipment_id}/events`
- `GET /shipments/{shipment_id}/tracking`
- `GET /shipments/live`
- `POST /alerts/evaluate`
- `GET /alerts`
- `GET /events/feed`
- `POST /reset`

## Local setup

```bash
cd projects/08-realtime-logistics-tracking
pip3 install -r requirements.txt
uvicorn app.main:app --reload --port 8007
```

## Run tests

```bash
cd projects/08-realtime-logistics-tracking
pytest -q
```

## Docker

```bash
cd projects/08-realtime-logistics-tracking
docker compose up --build
```
