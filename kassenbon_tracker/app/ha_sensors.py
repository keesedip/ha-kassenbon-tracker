"""Publish receipt cost metrics and averages as native Home Assistant sensors via Supervisor API."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.analytics import build_dashboard_analytics
from app.config import AppConfig
from app.database import Database

logger = logging.getLogger(__name__)


def build_sensor_payloads(analytics: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Build Home Assistant entity state payloads from current analytics."""
    currency = analytics.get("currency", "EUR")
    kpis = analytics["kpis"]
    date_range = analytics["date_range"]
    latest = analytics.get("latest_receipt")
    month_cats = analytics.get("current_month_categories", {})
    all_cats = {c["category"]: c["total"] for c in analytics.get("categories", [])}

    sensors: list[tuple[str, dict[str, Any]]] = [
        (
            "sensor.kassenbon_ausgaben_woche",
            {
                "state": kpis["current_week_total"],
                "attributes": {
                    "friendly_name": "Kassenbon Ausgaben (Diese Woche)",
                    "unit_of_measurement": currency,
                    "device_class": "monetary",
                    "state_class": "total",
                    "icon": "mdi:calendar-week",
                    "wochendurchschnitt": kpis["weekly_average"],
                },
            },
        ),
        (
            "sensor.kassenbon_ausgaben_monat",
            {
                "state": kpis["current_month_total"],
                "attributes": {
                    "friendly_name": "Kassenbon Ausgaben (Dieser Monat)",
                    "unit_of_measurement": currency,
                    "device_class": "monetary",
                    "state_class": "total",
                    "icon": "mdi:calendar-month",
                    "vormonat": kpis["previous_month_total"],
                    "veraenderung_prozent": kpis["month_over_month_pct"],
                    "monatsdurchschnitt": kpis["monthly_average"],
                    "kategorien": month_cats,
                },
            },
        ),
        (
            "sensor.kassenbon_ausgaben_jahr",
            {
                "state": kpis["current_year_total"],
                "attributes": {
                    "friendly_name": "Kassenbon Ausgaben (Dieses Jahr)",
                    "unit_of_measurement": currency,
                    "device_class": "monetary",
                    "state_class": "total",
                    "icon": "mdi:calendar",
                    "jahresdurchschnitt": kpis["yearly_average"],
                    "hochgerechnet": kpis["yearly_is_projected"],
                },
            },
        ),
        (
            "sensor.kassenbon_durchschnitt_woche",
            {
                "state": kpis["weekly_average"],
                "attributes": {
                    "friendly_name": "Kassenbon Wochendurchschnitt",
                    "unit_of_measurement": currency,
                    "device_class": "monetary",
                    "state_class": "measurement",
                    "icon": "mdi:chart-line",
                    "erfasste_wochen": date_range["weeks_covered"],
                },
            },
        ),
        (
            "sensor.kassenbon_durchschnitt_monat",
            {
                "state": kpis["monthly_average"],
                "attributes": {
                    "friendly_name": "Kassenbon Monatsdurchschnitt",
                    "unit_of_measurement": currency,
                    "device_class": "monetary",
                    "state_class": "measurement",
                    "icon": "mdi:chart-areaspline",
                    "erfasste_monate": date_range["months_covered"],
                },
            },
        ),
        (
            "sensor.kassenbon_durchschnitt_jahr",
            {
                "state": kpis["yearly_average"],
                "attributes": {
                    "friendly_name": "Kassenbon Jahresdurchschnitt",
                    "unit_of_measurement": currency,
                    "device_class": "monetary",
                    "state_class": "measurement",
                    "icon": "mdi:chart-bar",
                    "hochgerechnet": kpis["yearly_is_projected"],
                    "erfasste_jahre": date_range["years_covered"],
                },
            },
        ),
        (
            "sensor.kassenbon_letzter_einkauf",
            {
                "state": latest["total_amount"] if latest else 0.0,
                "attributes": {
                    "friendly_name": "Kassenbon Letzter Einkauf",
                    "unit_of_measurement": currency,
                    "device_class": "monetary",
                    "icon": "mdi:receipt-text",
                    "haendler": latest["merchant"] if latest else "Keine Daten",
                    "datum": latest["receipt_date"] if latest else None,
                    "artikelanzahl": latest["item_count"] if latest else 0,
                },
            },
        ),
        (
            "sensor.kassenbon_statistik",
            {
                "state": kpis["receipt_count"],
                "attributes": {
                    "friendly_name": "Kassenbon Statistik",
                    "unit_of_measurement": "Bons",
                    "icon": "mdi:counter",
                    "gesamtausgaben": kpis["total_spend"],
                    "artikel_gesamt": kpis["item_count"],
                    "durchschnitt_pro_einkauf": kpis["avg_per_receipt"],
                    "kategorien_gesamt": all_cats,
                    "kategorien_monat": month_cats,
                },
            },
        ),
    ]
    return sensors


def publish_ha_sensors(db: Database, config: AppConfig) -> dict[str, Any]:
    """Push sensor states to Home Assistant Supervisor Core API (or configured external HA URL)."""
    if not config.ha_sensors_enabled:
        return {"published": 0, "mode": "disabled"}

    ha_url = config.effective_ha_url
    ha_token = config.effective_ha_token
    analytics = build_dashboard_analytics(db, currency=config.currency)
    payloads = build_sensor_payloads(analytics)

    if not ha_url or not ha_token:
        return {
            "published": 0,
            "mode": "standalone",
            "preview": [{"entity_id": eid, **body} for eid, body in payloads],
        }

    headers = {
        "Authorization": f"Bearer {ha_token}",
        "Content-Type": "application/json",
    }
    published = 0
    errors: list[str] = []
    with httpx.Client(timeout=15.0) as client:
        for entity_id, body in payloads:
            try:
                resp = client.post(f"{ha_url}/states/{entity_id}", headers=headers, json=body)
                resp.raise_for_status()
                published += 1
            except Exception as exc:
                errors.append(f"{entity_id}: {exc}")
                logger.warning("Failed to publish HA sensor %s: %s", entity_id, exc)

    return {"published": published, "errors": errors, "mode": "home_assistant"}
