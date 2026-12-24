"""Publish receipt cost metrics as Home Assistant sensors via MQTT Auto-Discovery (preferred) or Supervisor REST API."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

import httpx

from app import __version__
from app.analytics import build_dashboard_analytics
from app.config import AppConfig
from app.database import Database

logger = logging.getLogger(__name__)

LAST_PUBLISH_STATUS: dict[str, Any] = {
    "mode": "pending",
    "published": 0,
    "total": 8,
    "errors": [],
    "updated_at": None,
}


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
                    "state_class": "total",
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


def _discover_supervisor_mqtt(config: AppConfig) -> dict[str, Any] | None:
    """Query Home Assistant Supervisor for an installed MQTT broker service (mqtt:want)."""
    token = config.supervisor_token
    if not token:
        return None
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(
                "http://supervisor/services/mqtt",
                headers={"Authorization": f"Bearer {token}"},
            )
            if resp.status_code != 200:
                return None
            payload = resp.json()
            data = payload.get("data") if isinstance(payload, dict) else None
            if isinstance(data, dict) and data.get("host"):
                return data
    except Exception as exc:
        logger.debug("Supervisor MQTT service not available: %s", exc)
    return None


def _publish_via_mqtt_discovery(
    mqtt_cfg: dict[str, Any], payloads: list[tuple[str, dict[str, Any]]]
) -> tuple[int, list[str]]:
    """Publish Home Assistant MQTT Auto-Discovery configs, retained states, and JSON attributes."""
    import paho.mqtt.client as mqtt

    host = str(mqtt_cfg.get("host", ""))
    port = int(mqtt_cfg.get("port") or 1883)
    username = mqtt_cfg.get("username") or None
    password = mqtt_cfg.get("password") or None
    use_ssl = bool(mqtt_cfg.get("ssl", False))

    device_block = {
        "identifiers": ["kassenbon_tracker"],
        "name": "Kassenbon Tracker",
        "manufacturer": "Kassenbon Tracker",
        "model": "Home Assistant App",
        "sw_version": __version__,
    }

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="kassenbon_tracker_addon",
    )
    if username:
        client.username_pw_set(username, password)
    if use_ssl:
        client.tls_set()

    published = 0
    errors: list[str] = []
    try:
        client.connect(host, port, keepalive=30)
        client.loop_start()
        for entity_id, body in payloads:
            object_id = entity_id.split(".", 1)[-1]
            attrs = dict(body.get("attributes", {}))
            state_topic = f"kassenbon_tracker/sensor/{object_id}/state"
            attr_topic = f"kassenbon_tracker/sensor/{object_id}/attributes"
            config_topic = f"homeassistant/sensor/kassenbon_tracker/{object_id}/config"

            friendly_name = attrs.pop("friendly_name", object_id)
            unit = attrs.pop("unit_of_measurement", None)
            device_class = attrs.pop("device_class", None)
            state_class = attrs.pop("state_class", None)
            icon = attrs.pop("icon", None)

            disc_payload: dict[str, Any] = {
                "name": friendly_name,
                "unique_id": f"kassenbon_tracker_{object_id}",
                "default_entity_id": entity_id,
                "state_topic": state_topic,
                "json_attributes_topic": attr_topic,
                "device": device_block,
            }
            if unit:
                disc_payload["unit_of_measurement"] = unit
            if device_class:
                disc_payload["device_class"] = device_class
            if state_class:
                disc_payload["state_class"] = state_class
            if icon:
                disc_payload["icon"] = icon

            info_cfg = client.publish(config_topic, json.dumps(disc_payload, ensure_ascii=False), qos=1, retain=True)
            info_cfg.wait_for_publish(timeout=5)
            info_st = client.publish(state_topic, str(body["state"]), qos=1, retain=True)
            info_st.wait_for_publish(timeout=5)
            info_at = client.publish(attr_topic, json.dumps(attrs, ensure_ascii=False), qos=1, retain=True)
            info_at.wait_for_publish(timeout=5)
            published += 1
    except Exception as exc:
        errors.append(f"MQTT ({host}:{port}): {exc}")
        logger.warning("MQTT discovery publish failed: %s", exc)
    finally:
        try:
            client.loop_stop()
            client.disconnect()
        except Exception:
            pass

    return published, errors


def _publish_via_rest_api(
    ha_url: str, ha_token: str, payloads: list[tuple[str, dict[str, Any]]]
) -> tuple[int, list[str]]:
    """Push entity states directly via Home Assistant Core REST API."""
    headers = {
        "Authorization": f"Bearer {ha_token}",
        "Content-Type": "application/json",
    }
    published = 0
    errors: list[str] = []
    with httpx.Client(timeout=15.0) as client:
        for entity_id, body in payloads:
            try:
                rest_body = {
                    "state": str(body["state"]),
                    "attributes": body.get("attributes", {}),
                }
                resp = client.post(f"{ha_url}/states/{entity_id}", headers=headers, json=rest_body)
                resp.raise_for_status()
                published += 1
            except Exception as exc:
                errors.append(f"{entity_id}: {exc}")
                logger.warning("Failed to publish HA REST sensor %s: %s", entity_id, exc)
    return published, errors


def publish_ha_sensors(db: Database, config: AppConfig) -> dict[str, Any]:
    """Publish sensor states to Home Assistant via MQTT Auto-Discovery (if available) or Core REST API."""
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    analytics = build_dashboard_analytics(db, currency=config.currency)
    payloads = build_sensor_payloads(analytics)

    if not config.ha_sensors_enabled:
        res = {"published": 0, "total": len(payloads), "mode": "disabled", "errors": [], "updated_at": now_iso}
        LAST_PUBLISH_STATUS.update(res)
        return res

    # 1. Try zero-config Supervisor MQTT Auto-Discovery first (creates real HA Device + Entity Registry entries)
    mqtt_cfg = _discover_supervisor_mqtt(config)
    if mqtt_cfg:
        pub, errs = _publish_via_mqtt_discovery(mqtt_cfg, payloads)
        if pub > 0 and not errs:
            res = {
                "published": pub,
                "total": len(payloads),
                "mode": "mqtt_discovery",
                "errors": [],
                "updated_at": now_iso,
            }
            LAST_PUBLISH_STATUS.update(res)
            logger.info("Published %d/%d sensors via Home Assistant MQTT Auto-Discovery.", pub, len(payloads))
            return res

    # 2. Fallback to Supervisor Core REST API (works without MQTT broker!)
    ha_url = config.effective_ha_url
    ha_token = config.effective_ha_token
    if not ha_url or not ha_token:
        res = {
            "published": 0,
            "total": len(payloads),
            "mode": "standalone",
            "errors": [],
            "updated_at": now_iso,
            "preview": [{"entity_id": eid, **body} for eid, body in payloads],
        }
        LAST_PUBLISH_STATUS.update({k: v for k, v in res.items() if k != "preview"})
        return res

    pub, errs = _publish_via_rest_api(ha_url, ha_token, payloads)
    res = {
        "published": pub,
        "total": len(payloads),
        "mode": "supervisor_rest",
        "errors": errs,
        "updated_at": now_iso,
    }
    LAST_PUBLISH_STATUS.update(res)
    if pub > 0:
        logger.info("Published %d/%d sensors via Home Assistant REST API (%s).", pub, len(payloads), ha_url)
    return res
