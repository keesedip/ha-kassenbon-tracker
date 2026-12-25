"""FastAPI application, APScheduler automation, and Home Assistant Ingress entrypoint."""

from __future__ import annotations

import csv
import io
import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import __version__
from app.ai_enhancer import enhance_with_ai
from app.analytics import build_dashboard_analytics
from app.categorizer import DEFAULT_CATEGORIES
from app.config import AppConfig, load_config
from app.database import Database
from app.demo import seed_demo_receipts
from app.ha_sensors import LAST_PUBLISH_STATUS, build_sensor_payloads, publish_ha_sensors
from app.ingestion import ingest_pdf_bytes, run_full_sync
from app.parser import parse_pdf_receipt

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

config: AppConfig = load_config()
logging.basicConfig(
    level=getattr(logging, config.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("kassenbon_tracker")

db = Database(config.db_path)
scheduler = BackgroundScheduler()
sync_lock = threading.Lock()


def _configure_scheduler() -> None:
    if scheduler.get_job("auto_sync"):
        scheduler.remove_job("auto_sync")

    # Keep HA REST sensors alive across Home Assistant Core restarts
    if config.ha_sensors_enabled:
        scheduler.add_job(
            _sensor_heartbeat_job,
            trigger=IntervalTrigger(minutes=15),
            id="sensor_heartbeat",
            replace_existing=True,
            max_instances=1,
        )

    mode = config.schedule_mode
    if mode == "manual":
        logger.info("Scheduler disabled (schedule_mode=manual).")
        return

    try:
        hour_str, min_str = config.schedule_time.split(":")
        hour, minute = int(hour_str), int(min_str)
    except Exception:
        hour, minute = 6, 30

    if mode == "daily":
        trigger = CronTrigger(hour=hour, minute=minute)
    elif mode == "weekly":
        trigger = CronTrigger(day_of_week=config.schedule_weekday or "sun", hour=hour, minute=minute)
    elif mode == "interval_hours":
        trigger = IntervalTrigger(hours=max(1, int(config.schedule_interval_hours or 24)))
    else:
        trigger = CronTrigger(hour=hour, minute=minute)

    scheduler.add_job(
        _scheduled_sync_job,
        trigger=trigger,
        id="auto_sync",
        replace_existing=True,
        max_instances=1,
    )
    logger.info("Scheduled automatic sync (mode=%s).", mode)


def _sensor_heartbeat_job() -> None:
    try:
        publish_ha_sensors(db=db, config=config)
    except Exception as exc:
        logger.debug("Periodic HA sensor publish failed: %s", exc)


def _scheduled_sync_job() -> None:
    if not sync_lock.acquire(blocking=False):
        logger.info("Sync already running, skipping scheduled tick.")
        return
    try:
        logger.info("Starting scheduled receipt sync...")
        result = run_full_sync(db=db, config=config, trigger="schedule")
        logger.info("Scheduled sync finished: %s", result["message"])
        publish_ha_sensors(db=db, config=config)
    finally:
        sync_lock.release()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _configure_scheduler()
    if not scheduler.running:
        scheduler.start()
    try:
        publish_ha_sensors(db=db, config=config)
    except Exception as exc:
        logger.warning("Initial HA sensor publish failed: %s", exc)
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title="Kassenbon Tracker",
    version=__version__,
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# --- Pydantic Models ---


class ReceiptUpdatePayload(BaseModel):
    merchant: str | None = None
    receipt_date: str | None = None
    total_amount: float | None = None


class ItemUpdatePayload(BaseModel):
    raw_name: str | None = None
    product_group: str | None = None
    category: str | None = None
    quantity: float | None = None
    total_price: float | None = None
    save_rule: bool = False
    rule_pattern: str | None = None
    apply_to_existing: bool = True


class RuleCreatePayload(BaseModel):
    pattern: str = Field(min_length=1, max_length=120)
    match_type: str = Field(default="contains", pattern="^(contains|regex|exact)$")
    category: str = Field(min_length=1, max_length=80)
    product_group: str = Field(default="", max_length=80)
    priority: int = Field(default=100, ge=1, le=1000)
    apply_to_existing: bool = True


class UiPreferencesPayload(BaseModel):
    date_preset: str = Field(default="all", pattern="^(all|30d|90d|ytd|12m|custom)$")
    start_date: str = Field(default="", max_length=20)
    end_date: str = Field(default="", max_length=20)
    granularity: str = Field(default="monthly", pattern="^(weekly|monthly|yearly)$")
    chart_mode: str = Field(default="total", pattern="^(total|stacked)$")


# --- UI Entrypoint ---


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    index_file = STATIC_DIR / "index.html"
    return HTMLResponse(index_file.read_text(encoding="utf-8"))


# --- Health & Status ---


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "version": __version__}


@app.get("/api/preferences")
def get_preferences() -> dict[str, Any]:
    defaults = {
        "date_preset": "all",
        "start_date": "",
        "end_date": "",
        "granularity": "monthly",
        "chart_mode": "total",
    }
    stored = db.get_ui_preferences()
    return {**defaults, **{k: v for k, v in stored.items() if k in defaults}}


@app.put("/api/preferences")
def update_preferences(payload: UiPreferencesPayload) -> dict[str, Any]:
    return db.save_ui_preferences(
        {
            "date_preset": payload.date_preset,
            "start_date": payload.start_date,
            "end_date": payload.end_date,
            "granularity": payload.granularity,
            "chart_mode": payload.chart_mode,
        }
    )


@app.get("/api/status")
def get_status() -> dict[str, Any]:
    job = scheduler.get_job("auto_sync")
    next_run = job.next_run_time.isoformat() if (job and job.next_run_time) else None
    analytics = build_dashboard_analytics(db=db, currency=config.currency)
    sensors_preview = [
        {"entity_id": eid, "state": payload["state"], "attributes": payload["attributes"]}
        for eid, payload in build_sensor_payloads(analytics)
    ]
    return {
        "version": __version__,
        "config": config.to_public_dict(),
        "scheduler": {
            "running": scheduler.running,
            "next_run": next_run,
        },
        "sync_logs": db.list_sync_logs(limit=15),
        "sensors_preview": sensors_preview,
        "last_sensor_publish": dict(LAST_PUBLISH_STATUS),
    }


# --- Analytics ---


@app.get("/api/analytics")
def get_analytics(
    granularity: str = Query("monthly", pattern="^(weekly|monthly|yearly)$"),
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    merchant: str | None = Query(None),
    category: str | None = Query(None),
) -> dict[str, Any]:
    return build_dashboard_analytics(
        db=db,
        currency=config.currency,
        start_date=start_date or None,
        end_date=end_date or None,
        merchant=merchant or None,
        category=category or None,
        granularity=granularity,
    )


# --- Receipts ---


@app.get("/api/receipts")
def list_receipts(
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    merchant: str | None = Query(None),
    search: str | None = Query(None),
    limit: int = Query(200, ge=1, le=1000),
) -> dict[str, Any]:
    return {
        "receipts": db.list_receipts(
            start_date=start_date or None,
            end_date=end_date or None,
            merchant=merchant or None,
            search=search or None,
            limit=limit,
        )
    }


@app.get("/api/receipts/{receipt_id}")
def get_receipt(receipt_id: int) -> dict[str, Any]:
    rec = db.get_receipt(receipt_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Kassenbon nicht gefunden.")
    return rec


@app.get("/api/receipts/{receipt_id}/pdf")
def download_receipt_pdf(receipt_id: int):
    rec = db.get_receipt(receipt_id)
    if not rec or not rec.get("pdf_path"):
        raise HTTPException(status_code=404, detail="Original-PDF nicht vorhanden.")
    pdf_file = Path(rec["pdf_path"])
    if not pdf_file.exists():
        raise HTTPException(status_code=404, detail="PDF-Datei auf Datenträger nicht gefunden.")
    return FileResponse(path=str(pdf_file), media_type="application/pdf", filename=rec["filename"])


@app.patch("/api/receipts/{receipt_id}")
def update_receipt(receipt_id: int, payload: ReceiptUpdatePayload) -> dict[str, Any]:
    ok = db.update_receipt(
        receipt_id=receipt_id,
        merchant=payload.merchant,
        receipt_date=payload.receipt_date,
        total_amount=payload.total_amount,
    )
    if not ok:
        raise HTTPException(status_code=404, detail="Kassenbon nicht gefunden.")
    publish_ha_sensors(db=db, config=config)
    return db.get_receipt(receipt_id) or {}


@app.post("/api/receipts/{receipt_id}/reparse")
def reparse_receipt(receipt_id: int) -> dict[str, Any]:
    rec = db.get_receipt(receipt_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Kassenbon nicht gefunden.")
    pdf_path = Path(rec["pdf_path"]) if rec.get("pdf_path") else None
    if not pdf_path or not pdf_path.exists():
        raise HTTPException(status_code=400, detail="Kein Original-PDF für erneutes Auslesen gespeichert.")

    custom_rules = db.list_rules()
    parsed = parse_pdf_receipt(
        pdf_bytes=pdf_path.read_bytes(),
        filename=rec["filename"],
        custom_rules=custom_rules,
        ocr_enabled=config.ocr_enabled,
        currency=config.currency,
    )
    parsed = enhance_with_ai(config=config, local_result=parsed, custom_rules=custom_rules)
    db.replace_receipt_parse(receipt_id, parsed)
    publish_ha_sensors(db=db, config=config)
    return db.get_receipt(receipt_id) or {}


@app.delete("/api/receipts/{receipt_id}")
def delete_receipt(receipt_id: int) -> dict[str, Any]:
    pdf_path = db.delete_receipt(receipt_id)
    if pdf_path is None:
        raise HTTPException(status_code=404, detail="Kassenbon nicht gefunden.")
    if pdf_path:
        try:
            Path(pdf_path).unlink(missing_ok=True)
        except OSError:
            pass
    publish_ha_sensors(db=db, config=config)
    return {"deleted": True, "id": receipt_id}


# --- Items ---


@app.patch("/api/items/{item_id}")
def update_item(item_id: int, payload: ItemUpdatePayload) -> dict[str, Any]:
    updated = db.update_item(
        item_id=item_id,
        raw_name=payload.raw_name,
        product_group=payload.product_group,
        category=payload.category,
        quantity=payload.quantity,
        total_price=payload.total_price,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Artikel nicht gefunden.")

    rule_id = None
    reapplied = 0
    if payload.save_rule and (payload.category or updated["category"]):
        pattern = (payload.rule_pattern or updated["raw_name"]).strip()
        if pattern:
            rule_id = db.add_rule(
                pattern=pattern,
                category=payload.category or updated["category"],
                product_group=payload.product_group or updated["product_group"],
                match_type="contains",
                priority=120,
            )
            if payload.apply_to_existing:
                reapplied = db.reapply_all_rules(include_manual_overrides=False)

    publish_ha_sensors(db=db, config=config)
    return {"item": updated, "rule_id": rule_id, "reapplied_count": reapplied}


# --- Categories & Rules ---


@app.get("/api/categories")
def list_categories() -> dict[str, Any]:
    return {
        "categories": [
            {"name": c.name, "color": c.color, "icon": c.icon} for c in DEFAULT_CATEGORIES
        ]
    }


@app.get("/api/rules")
def list_rules() -> dict[str, Any]:
    return {"rules": [r.__dict__ for r in db.list_rules()]}


@app.post("/api/rules")
def create_rule(payload: RuleCreatePayload) -> dict[str, Any]:
    rule_id = db.add_rule(
        pattern=payload.pattern,
        category=payload.category,
        product_group=payload.product_group,
        match_type=payload.match_type,
        priority=payload.priority,
    )
    reapplied = db.reapply_all_rules(include_manual_overrides=False) if payload.apply_to_existing else 0
    if reapplied:
        publish_ha_sensors(db=db, config=config)
    return {"id": rule_id, "reapplied_count": reapplied}


@app.delete("/api/rules/{rule_id}")
def delete_rule(rule_id: int) -> dict[str, Any]:
    if not db.delete_rule(rule_id):
        raise HTTPException(status_code=404, detail="Regel nicht gefunden.")
    return {"deleted": True, "id": rule_id}


@app.post("/api/rules/reapply")
def reapply_rules(include_manual_overrides: bool = Query(False)) -> dict[str, Any]:
    updated = db.reapply_all_rules(include_manual_overrides=include_manual_overrides)
    publish_ha_sensors(db=db, config=config)
    return {"updated_count": updated}


# --- Upload, Sync, Sensors, Export, Demo ---


@app.post("/api/upload")
async def upload_pdfs(files: list[UploadFile] = File(...)) -> dict[str, Any]:
    results = []
    imported = 0
    duplicates = 0
    errors = 0

    for up in files:
        content = await up.read()
        if not content:
            continue
        res = ingest_pdf_bytes(
            db=db,
            config=config,
            pdf_bytes=content,
            filename=up.filename or "upload.pdf",
            source="upload",
            source_ref="Web-Upload",
        )
        results.append(res.__dict__)
        if res.status == "imported":
            imported += 1
        elif res.status == "duplicate":
            duplicates += 1
        else:
            errors += 1

    if imported > 0:
        publish_ha_sensors(db=db, config=config)

    return {
        "imported": imported,
        "duplicates": duplicates,
        "errors": errors,
        "results": results,
    }


@app.post("/api/sync")
def trigger_sync() -> dict[str, Any]:
    if not sync_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Synchronisation läuft bereits.")
    try:
        sync_res = run_full_sync(db=db, config=config, trigger="manual")
        sensor_res = publish_ha_sensors(db=db, config=config)
        return {"sync": sync_res, "sensors": sensor_res}
    finally:
        sync_lock.release()


@app.post("/api/sensors/publish")
def trigger_sensor_publish() -> dict[str, Any]:
    return publish_ha_sensors(db=db, config=config)


@app.post("/api/demo-data")
def load_demo_data() -> dict[str, Any]:
    imported = seed_demo_receipts(db=db, config=config)
    publish_ha_sensors(db=db, config=config)
    return {"imported": imported}


@app.get("/api/export/csv")
def export_csv(
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    merchant: str | None = Query(None),
    category: str | None = Query(None),
):
    items = db.get_all_items_with_receipts(
        start_date=start_date or None,
        end_date=end_date or None,
        merchant=merchant or None,
        category=category or None,
    )
    buf = io.StringIO()
    # UTF-8 BOM for seamless German Excel opening
    buf.write("\ufeff")
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(
        [
            "Datum",
            "Händler",
            "Kategorie",
            "Produktgruppe",
            "Artikel (Bon)",
            "Menge",
            "Einheit",
            "Einzelpreis",
            "Gesamtpreis",
            "Währung",
        ]
    )
    for it in items:
        writer.writerow(
            [
                it["receipt_date"],
                it["merchant"],
                it["category"],
                it["product_group"],
                it["raw_name"],
                f"{it['quantity']:.3f}".rstrip("0").rstrip(".").replace(".", ","),
                it["unit"],
                f"{it['unit_price']:.2f}".replace(".", ","),
                f"{it['total_price']:.2f}".replace(".", ","),
                it["currency"],
            ]
        )

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="kassenbons_export.csv"'},
    )
