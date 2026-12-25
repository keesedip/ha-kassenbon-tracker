"""End-to-end and unit tests for Kassenbon Tracker (real PDF parsing, analytics, rules, API, HA sensors)."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Add kassenbon_tracker to sys.path
ADDON_DIR = Path(__file__).resolve().parent.parent / "kassenbon_tracker"
if str(ADDON_DIR) not in sys.path:
    sys.path.insert(0, str(ADDON_DIR))


def build_minimal_pdf(lines: list[str]) -> bytes:
    """Create a real, standards-compliant single-page PDF containing the given text lines."""
    def _pdf_escape(s: str) -> str:
        # Use Latin-1 encodable characters for built-in Type1 Helvetica font
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    stream_lines = ["BT", "/F1 10 Tf", "40 780 Td", "14 TL"]
    for idx, line in enumerate(lines):
        esc = _pdf_escape(line)
        if idx == 0:
            stream_lines.append(f"({esc}) Tj")
        else:
            stream_lines.append(f"T* ({esc}) Tj")
    stream_lines.append("ET")
    stream_bytes = "\n".join(stream_lines).encode("latin-1", errors="replace")

    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>\nendobj\n",
        f"5 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
        + stream_bytes
        + b"\nendstream\nendobj\n",
    ]

    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(buf))
        buf.extend(obj)

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(buf)


def test_real_pdf_parsing_rewe_receipt():
    from app.parser import parse_pdf_receipt

    rewe_lines = [
        "REWE Markt GmbH",
        "Hauptstrasse 12, 80331 Muenchen",
        "Datum: 15.11.2026  Uhrzeit: 18:14",
        "----------------------------------------",
        "JA! H-VOLLMILCH 3,5% 1L           2,18 B",
        "  2 Stk x 1,09",
        "REWE BIO BANANEN                  1,89 B",
        "  0,790 kg x 2,39 EUR/kg",
        "KERRYGOLD ORIG. BUTTER            2,49 B",
        "GEROLSTEINER SPRUDEL 6X1,5L       4,99 A",
        "PFAND 6X0,25 EINWEG               1,50 A",
        "PFAND RUECKGABE                  -1,00 A",
        "PAYBACK COUPON RABATT            -1,50 B",
        "----------------------------------------",
        "SUMME EUR                        10,55",
        "EC-KARTE                         10,55",
    ]
    pdf_bytes = build_minimal_pdf(rewe_lines)
    parsed = parse_pdf_receipt(pdf_bytes, filename="rewe_ebon.pdf", ocr_enabled=False)

    assert parsed.merchant == "REWE"
    assert parsed.receipt_date == "2026-11-15"
    assert parsed.receipt_time == "18:14"
    assert parsed.total_amount == 10.55
    assert parsed.confidence >= 0.95
    assert len(parsed.items) == 7

    by_name = {i.raw_name: i for i in parsed.items}
    milk = by_name["JA! H-VOLLMILCH 3,5% 1L"]
    assert milk.category == "Milchprodukte & Eier"
    assert milk.product_group == "Milch"
    assert milk.quantity == 2.0
    assert milk.unit_price == 1.09
    assert milk.total_price == 2.18

    bananas = by_name["REWE BIO BANANEN"]
    assert bananas.category == "Obst & Gemüse"
    assert bananas.product_group == "Bananen"
    assert bananas.unit == "kg"
    assert pytest.approx(bananas.quantity, rel=1e-2) == 0.79

    deposit_ret = by_name["PFAND RUECKGABE"]
    assert deposit_ret.is_deposit is True
    assert deposit_ret.category == "Pfand & Leergut"
    assert deposit_ret.total_price == -1.00

    discount = by_name["PAYBACK COUPON RABATT"]
    assert discount.is_discount is True
    assert discount.category == "Rabatte & Coupons"
    assert discount.total_price == -1.50


def test_trailing_minus_and_multiline_item():
    from app.parser import parse_receipt_text

    lidl_text = """
    LIDL Dienstleistung GmbH
    10.10.2026 09:45
    MILBONA SKYR NATUR 500G
      2 x 1,49                       2,98 B
    LIDL PLUS RABATT                 0,50- B
    ZU ZAHLEN                        2,48
    """
    parsed = parse_receipt_text(lidl_text, filename="lidl.pdf")
    assert parsed.merchant == "LIDL"
    assert parsed.total_amount == 2.48
    assert len(parsed.items) == 2
    skyr = next(i for i in parsed.items if "SKYR" in i.raw_name)
    assert skyr.quantity == 2.0
    assert skyr.unit_price == 1.49
    assert skyr.total_price == 2.98
    rabatt = next(i for i in parsed.items if "RABATT" in i.raw_name)
    assert rabatt.total_price == -0.50
    assert rabatt.category == "Rabatte & Coupons"


def test_edeka_inline_qty_and_compound_categories():
    from app.parser import parse_receipt_text

    edeka_text = """
    EDEKA Markt
    19.12.2026 14:15
    jolea Handcreme                   0,99 A
    Bio E.Haferflocken 0,85 € x 2     1,70 B
    Bio E.Finn Brød 0,95 € x 2        1,90 B
    SUMME EUR                         4,59
    """
    parsed = parse_receipt_text(edeka_text, filename="edeka_app.pdf")
    assert parsed.merchant == "EDEKA"
    assert parsed.total_amount == 4.59
    assert parsed.confidence >= 0.95
    assert len(parsed.items) == 3

    creme = next(i for i in parsed.items if "Handcreme" in i.raw_name)
    assert creme.category == "Drogerie & Hygiene"

    oats = next(i for i in parsed.items if "Haferflocken" in i.raw_name)
    assert oats.quantity == 2.0
    assert oats.unit_price == 0.85
    assert oats.total_price == 1.70
    assert oats.category == "Grundnahrungsmittel & Konserven"

    bread = next(i for i in parsed.items if "Brød" in i.raw_name)
    assert bread.quantity == 2.0
    assert bread.unit_price == 0.95
    assert bread.category == "Backwaren & Brot"


def test_kaufland_not_misclassified_as_netto_due_to_vat_table():
    from app.parser import detect_merchant

    # Typical Kaufland eBon where the top logo is a graphic image (no "Kaufland" text in header)
    # and the VAT summary table contains "Netto" and "Brutto"
    kaufland_no_logo_text = """
    Musterstraße 10
    12345 Musterstadt
    Tel. 01234/56789
    K-CLASSIC VOLLMILCH 1L            1,09 B
    BANANEN                           1,49 B
    SUMME                             2,58
    Steuer %   Netto   MwSt   Brutto
    B  7,00%    2,41   0,17     2,58
    """
    assert detect_merchant(kaufland_no_logo_text, filename="bon_1234.pdf") == "Kaufland"
    assert detect_merchant(kaufland_no_logo_text, filename="Kaufland_2026-12-20.pdf") == "Kaufland"

    # Generic unknown receipt with VAT "Netto" column must NEVER be misclassified as Netto
    generic_with_vat = """
    Hofladen Meyer
    Kartoffeln 2kg                    3,00 B
    SUMME                             3,00
    Steuer     Netto   MwSt   Brutto
    7,0%        2,80   0,20     3,00
    """
    assert detect_merchant(generic_with_vat, filename="scan_001.pdf") != "Netto"

    # Real Netto Marken-Discount receipt must still be detected as Netto
    real_netto = """
    Netto Marken-Discount Stiftung & Co. KG
    Hauptstr. 5
    MILCH                             1,09 B
    SUMME                             1,09
    """
    assert detect_merchant(real_netto, filename="bon.pdf") == "Netto"


def test_full_api_workflow_upload_analytics_rules_sensors(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("KT_WATCH_FOLDER", str(tmp_path / "watch"))
    monkeypatch.setenv("KT_SCHEDULE_MODE", "manual")

    # Reload app.main cleanly with test DATA_DIR
    if "app.main" in sys.modules:
        del sys.modules["app.main"]
    main_mod = importlib.import_module("app.main")

    with TestClient(main_mod.app) as client:
        # 1. Health check & Ingress HTML
        assert client.get("/api/health").status_code == 200
        html_resp = client.get("/")
        assert html_resp.status_code == 200
        assert 'src="static/app.js"' in html_resp.text  # Relative path for HA Ingress

        # 2. Upload 2 real PDF receipts across 2 months
        pdf1 = build_minimal_pdf([
            "REWE Markt GmbH",
            "Datum: 05.10.2026 12:00",
            "JA! H-VOLLMILCH 3,5% 1L           1,00 B",
            "SPEZIAL ARTIKEL XYZ               4,00 A",
            "SUMME EUR                         5,00",
        ])
        pdf2 = build_minimal_pdf([
            "dm-drogerie markt",
            "Datum: 20.11.2026 14:30",
            "ELMEX ZAHNPASTA 75ML              3,50 A",
            "SPEZIAL ARTIKEL XYZ               4,50 A",
            "SUMME EUR                         8,00",
        ])

        up_resp = client.post(
            "/api/upload",
            files=[
                ("files", ("rewe_oct.pdf", pdf1, "application/pdf")),
                ("files", ("dm_nov.pdf", pdf2, "application/pdf")),
            ],
        )
        assert up_resp.status_code == 200
        up_data = up_resp.json()
        assert up_data["imported"] == 2
        assert up_data["duplicates"] == 0

        # 3. Duplicate upload protection
        dup_resp = client.post(
            "/api/upload",
            files=[("files", ("rewe_oct_copy.pdf", pdf1, "application/pdf"))],
        )
        assert dup_resp.json()["duplicates"] == 1
        assert dup_resp.json()["imported"] == 0

        # 4. Analytics (monthly, weekly, yearly averages)
        ana = client.get("/api/analytics?granularity=monthly").json()
        assert ana["kpis"]["total_spend"] == 13.0
        assert ana["kpis"]["receipt_count"] == 2
        assert ana["kpis"]["monthly_average"] == 6.5  # Oct + Nov = 2 months -> 13 / 2
        assert ana["kpis"]["yearly_average"] == 78.0  # projected 6.5 * 12
        assert ana["kpis"]["weekly_average"] > 0
        assert len(ana["timeline"]["points"]) == 2

        # Verify price trend for SPEZIAL ARTIKEL XYZ (4.00 -> 4.50 = +12.5%)
        xyz_prod = next(p for p in ana["products"] if "Spezial Artikel" in p["product_group"])
        assert xyz_prod["price_trend_pct"] == 12.5

        # 5. Learn custom rule from item update & verify retroactive application
        rec_list = client.get("/api/receipts").json()["receipts"]
        assert len(rec_list) == 2
        rec_detail = client.get(f"/api/receipts/{rec_list[0]['id']}").json()
        xyz_item = next(i for i in rec_detail["items"] if "SPEZIAL ARTIKEL XYZ" in i["raw_name"])

        patch_resp = client.patch(
            f"/api/items/{xyz_item['id']}",
            json={
                "category": "Kaffee & Tee",
                "product_group": "Spezialkaffee",
                "save_rule": True,
                "rule_pattern": "SPEZIAL ARTIKEL XYZ",
                "apply_to_existing": True,
            },
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["rule_id"] is not None
        assert patch_resp.json()["reapplied_count"] >= 1

        # Both receipts' XYZ items should now belong to "Kaffee & Tee" / "Spezialkaffee"
        ana_after = client.get("/api/analytics").json()
        coffee_cat = next(c for c in ana_after["categories"] if c["category"] == "Kaffee & Tee")
        assert coffee_cat["total"] == 8.5

        # 6. Watch folder sync test
        watch_dir = tmp_path / "watch"
        watch_dir.mkdir(parents=True, exist_ok=True)
        pdf3 = build_minimal_pdf([
            "EDEKA Center",
            "Datum: 25.11.2026 16:00",
            "BARILLA SPAGHETTI NO.5            1,99 B",
            "SUMME EUR                         1,99",
        ])
        (watch_dir / "edeka_nov.pdf").write_bytes(pdf3)
        sync_resp = client.post("/api/sync").json()
        assert sync_resp["sync"]["imported_count"] == 1

        # 7. HA sensors preview & CSV export
        status_data = client.get("/api/status").json()
        sensor_ids = {s["entity_id"] for s in status_data["sensors_preview"]}
        assert "sensor.kassenbon_ausgaben_monat" in sensor_ids
        assert "sensor.kassenbon_durchschnitt_woche" in sensor_ids
        assert "sensor.kassenbon_durchschnitt_monat" in sensor_ids
        assert "sensor.kassenbon_durchschnitt_jahr" in sensor_ids
        for s in status_data["sensors_preview"]:
            attrs = s["attributes"]
            if attrs.get("device_class") == "monetary":
                assert attrs.get("state_class") != "measurement"

        csv_resp = client.get("/api/export/csv")
        assert csv_resp.status_code == 200
        assert "Spezialkaffee" in csv_resp.text
        assert "EDEKA" in csv_resp.text

        # 8. Persistent UI preferences (timeframe & chart settings)
        prefs_default = client.get("/api/preferences").json()
        assert prefs_default["date_preset"] == "all"
        saved_prefs = client.put(
            "/api/preferences",
            json={
                "date_preset": "90d",
                "start_date": "",
                "end_date": "",
                "granularity": "weekly",
                "chart_mode": "stacked",
            },
        ).json()
        assert saved_prefs["date_preset"] == "90d"
        reloaded_prefs = client.get("/api/preferences").json()
        assert reloaded_prefs["date_preset"] == "90d"
        assert reloaded_prefs["granularity"] == "weekly"
        assert reloaded_prefs["chart_mode"] == "stacked"
