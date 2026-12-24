"""German PDF receipt parser with pdfplumber layout extraction and optional Tesseract OCR."""

from __future__ import annotations

import io
import logging
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Iterable

from app.categorizer import CustomRule, categorize_item

logger = logging.getLogger(__name__)


@dataclass
class ParsedItem:
    raw_name: str
    product_group: str
    category: str
    quantity: float = 1.0
    unit: str = "Stk"
    unit_price: float = 0.0
    total_price: float = 0.0
    tax_class: str = ""
    is_deposit: bool = False
    is_discount: bool = False


@dataclass
class ParsedReceipt:
    merchant: str
    receipt_date: str  # YYYY-MM-DD
    receipt_time: str = ""
    total_amount: float = 0.0
    currency: str = "EUR"
    items: list[ParsedItem] = field(default_factory=list)
    raw_text: str = ""
    parser_used: str = "local"
    confidence: float = 0.0
    warnings: list[str] = field(default_factory=list)


# Merchant recognition patterns (regex -> canonical display name)
# Note: bare "netto" is intentionally NOT here because German VAT tables always contain "Netto / Brutto".
MERCHANT_PATTERNS: list[tuple[str, str]] = [
    (r"\brewe\b", "REWE"),
    (r"\bedeka\b|\be[- ]?center\b|\be[- ]?neukauf\b", "EDEKA"),
    (r"\blidl\b", "LIDL"),
    (r"\baldi\s*s[üu]d\b", "ALDI Süd"),
    (r"\baldi\s*nord\b", "ALDI Nord"),
    (r"\baldi\b", "ALDI"),
    (r"\bkaufland\b", "Kaufland"),
    (r"\bnetto\s*marken[- ]?discount\b|\bnetto\s+marken\b|\bnetto\s+aps\b|\bnetto[- ]?online\.de\b|\bwww\.netto\b", "Netto"),
    (r"\bpenny\b", "PENNY"),
    (r"\bdm[- ]?drogerie\b|\bdm\s+markt\b|\bwww\.dm\.de\b", "dm"),
    (r"\brossmann\b", "Rossmann"),
    (r"\bm[üu]ller\s*(drogerie|handels|ltd)\b", "Müller"),
    (r"\btegut\b", "tegut"),
    (r"\bglobus\b", "Globus"),
    (r"\bnorma\b", "NORMA"),
    (r"\balnatura\b", "Alnatura"),
    (r"\bdenn'?s\b", "denn's Biomarkt"),
    (r"\bbio\s*company\b", "BIO COMPANY"),
    (r"\bmetro\b", "METRO"),
    (r"\bhit\s*markt\b|\bhit\s*handels\b", "HIT"),
    (r"\bikea\b", "IKEA"),
    (r"\bbauhaus\b", "BAUHAUS"),
    (r"\bobi\b", "OBI"),
    (r"\bhornbach\b", "HORNBACH"),
    (r"\btoom\b", "toom"),
    (r"\bfressnapf\b", "Fressnapf"),
    (r"\bapotheke\b", "Apotheke"),
    (r"\bb[äa]ckerei\b", "Bäckerei"),
]

# Exclusive store private-label / loyalty signals used as fallback when a receipt's logo is an image
PRIVATE_LABEL_MERCHANT_PATTERNS: list[tuple[str, str]] = [
    (r"\bk[- ]?classic\b|\bk[- ]?bio\b|\bk[- ]?purland\b|\bk[- ]?faves\b|\bk[- ]?take\s*it\s*veggie\b|\bk[- ]?card\b", "Kaufland"),
    (r"\bja!\b|\brewe\s*beste\s*wahl\b|\brewe\s*feine\s*welt\b", "REWE"),
    (r"\bgut\s*&\s*g[üu]nstig\b|\bg&g\b|\bedeka\s*bio\b", "EDEKA"),
    (r"\bmilbona\b|\blidl\s*plus\b|\bsolevita\b|\bfreeway\b|\bcien\b", "LIDL"),
    (r"\bbalea\b|\bdenkmit\b|\bdm\s*bio\b|\bsanft\s*&\s*sicher\b", "dm"),
    (r"\bisana\b|\bdomol\b|\benerbio\b|\balterra\b", "Rossmann"),
    (r"\bmilsani\b|\btandil\b|\brio\s*d'oro\b|\bgut\s*drei\s*eichen\b", "ALDI"),
]

# Header-only Netto check (must NOT be on a VAT/tax line containing Brutto/MwSt/Steuer/%)
HEADER_NETTO_RE = re.compile(r"(?i)^\s*netto(?:\s+(?:markt|filiale|discount))?\s*$")
VAT_CONTEXT_RE = re.compile(r"(?i)\b(brutto|mwst|ust|steuer|summe|betrag|eur)\b|%")

# Lines that indicate summary / payment / metadata rather than purchased items
NON_ITEM_PATTERNS = re.compile(
    r"(?i)^(?:"
    r".*\b(?:summe|gesamt(?:betrag|summe)?|zu\s+zahlen|endbetrag|rechnungsbetrag|zwischensumme|"
    r"subtotal|total|bar(?:zahlung)?|gegeben|r[üu]ckgeld|wechselgeld|ec[- ]?karte|girocard|"
    r"kartenzahlung|visa|mastercard|maestro|debit|credit|apple\s*pay|google\s*pay|"
    r"mwst|ust[- ]?id|steuer|netto|brutto|umsatzsteuer|beleg[- ]?nr|bon[- ]?nr|kassen[- ]?nr|"
    r"tse[- ]?|signatur|seriennummer|transaktion|pr[üu]fwert|vielen\s+dank|auf\s+wiedersehen|"
    r"payback\s*punkte|punkte\s*(?:alt|neu|basis|extra)|gespart|ihr\s*vorteil|anzahl\s*artikel|"
    r"posten|positionen|kassierer|bediener|filiale|markt[- ]?nr|tel\.|telefon|ust\.|uid|"
    r"uhrzeit|datum|kundenbeleg|h[äa]ndlerbeleg|autorisierung|genehmigungsnr|terminal|"
    r"iban|bic|sepa|lastschrift|kontaktlos|pin\s+ok|zahlung\s+erfolgt)\b.*"
    r"|^[A-D12]\s+\d{1,2}[.,]\d\s*%.*"
    r"|^\d{1,2}[.,]\d\s*%\s+.*"
    r"|^[=\-*_~#]{3,}$"
    r")$"
)

# Stop parsing items once total / payment section starts
SECTION_END_PATTERNS = re.compile(
    r"(?i)^\s*(?:summe|gesamt(?:betrag|summe)?|zu\s+zahlen|endbetrag|total|geg\.\s*bar|barzahlung|ec-karte|girocard)\b"
)

# German price at end of line: optional leading minus, digits, comma/dot, 2 decimals, optional trailing minus, optional tax flag
PRICE_LINE_RE = re.compile(
    r"^(?P<name>.+?)\s+(?P<sign>-)?(?P<amount>\d{1,4}[.,]\d{2})(?P<trail_minus>-)?(?:\s*(?P<eur>€|EUR))?(?:\s+(?P<tax>[A-D12*]{1,2}))?\s*$"
)

# Standalone quantity / weight detail lines:
# e.g. "2 Stk x 1,49" | "3 x 0,99 EUR" | "0,642 kg x 2,99 EUR/kg" | "2 * 1,29"
QTY_DETAIL_RE = re.compile(
    r"^\s*(?P<qty>\d+(?:[.,]\d+)?)\s*(?P<unit>kg|g|l|ml|stk\.?|st\.?|x|\*)?\s*[xX\*]\s*(?P<unit_price>\d{1,4}[.,]\d{2,3})\s*(?:€|EUR)?(?:/(?P<per_unit>kg|g|l|stk))?(?:\s+(?P<line_total>-?\d{1,4}[.,]\d{2}-?)(?:\s+[A-D12*])?)?\s*$",
    re.IGNORECASE,
)

# Inline quantity prefix on item name: "2x BANANEN", "3 x MILCH"
INLINE_QTY_RE = re.compile(r"^(?P<qty>\d+)\s*[xX\*]\s+(?P<rest>.+)$")

# Inline EDEKA App suffix before total price: "Bio E.Haferflocken 0,85 € x 2"
INLINE_UNIT_QTY_SUFFIX_RE = re.compile(
    r"^(?P<rest>.+?)\s*(?P<unit_price>\d{1,4}[.,]\d{2})\s*(?:€|EUR)\s*[xX\*]\s*(?P<qty>\d+(?:[.,]\d+)?)\s*$"
)

# Total extraction patterns
TOTAL_LINE_RE = re.compile(
    r"(?i)(?:summe|gesamt(?:betrag|summe)?|zu\s+zahlen|endbetrag|total)(?:\s+(?:eur|€))?\s*[:.]?\s*(?P<amount>\d{1,5}[.,]\d{2})\s*(?:€|EUR)?\b"
)

# Date patterns
DATE_DMY_RE = re.compile(r"\b(?P<d>[0-3]?\d)\.(?P<m>[01]?\d)\.(?P<y>20\d{2}|\d{2})\b")
DATE_YMD_RE = re.compile(r"\b(?P<y>20\d{2})-(?P<m>[01]\d)-(?P<d>[0-3]\d)\b")
TIME_RE = re.compile(r"\b(?P<h>[0-2]\d):(?P<m>[0-5]\d)(?::\d{2})?\b")

DEPOSIT_RE = re.compile(r"(?i)\b(pfand|leergut|einwegpfand|mehrwegpfand|dpg)\b")
DISCOUNT_RE = re.compile(r"(?i)\b(rabatt|coupon|aktion|nachlass|sofortrabatt|lidl\s*plus|preisvorteil|gutschein)\b")


def _to_float(val: str) -> float:
    cleaned = val.strip().replace(" ", "")
    # Handle German thousands separator if both dot and comma exist (e.g. 1.234,56)
    if "." in cleaned and "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    else:
        cleaned = cleaned.replace(",", ".")
    return float(cleaned)


def _extract_text_pdfplumber(pdf_bytes: bytes) -> str:
    try:
        import pdfplumber

        pages_text: list[str] = []
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page in pdf.pages:
                # Default word-grouped extraction keeps left/right columns on one line
                # without fixed-grid character interleaving (common on EDEKA eBons).
                txt = page.extract_text(x_tolerance=2, y_tolerance=3) or ""
                if not txt.strip():
                    txt = page.extract_text(layout=True) or ""
                if txt.strip():
                    pages_text.append(txt)
        return "\n".join(pages_text)
    except Exception as exc:
        logger.debug("pdfplumber extraction failed: %s", exc)
        return ""


def _extract_text_pypdf(pdf_bytes: bytes) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages)
    except Exception as exc:
        logger.debug("pypdf extraction failed: %s", exc)
        return ""


def _extract_text_ocr(pdf_bytes: bytes) -> str:
    """Convert PDF pages to images with pdftoppm and run German Tesseract OCR."""
    if not shutil.which("pdftoppm") or not shutil.which("tesseract"):
        logger.warning("OCR skipped: pdftoppm or tesseract not installed on system.")
        return ""
    try:
        import pytesseract
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = Path(tmpdir) / "receipt.pdf"
            pdf_path.write_bytes(pdf_bytes)
            out_prefix = str(Path(tmpdir) / "page")
            subprocess.run(
                ["pdftoppm", "-png", "-r", "250", str(pdf_path), out_prefix],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=45,
            )
            images = sorted(Path(tmpdir).glob("page-*.png"))
            texts: list[str] = []
            for img_path in images:
                with Image.open(img_path) as img:
                    # Try German first, fallback to English/default
                    try:
                        txt = pytesseract.image_to_string(img, lang="deu", config="--psm 6")
                    except Exception:
                        txt = pytesseract.image_to_string(img, config="--psm 6")
                    if txt.strip():
                        texts.append(txt)
            return "\n".join(texts)
    except Exception as exc:
        logger.warning("OCR extraction failed: %s", exc)
        return ""


def extract_pdf_text(pdf_bytes: bytes, ocr_enabled: bool = True) -> tuple[str, bool]:
    """Return (extracted_text, used_ocr)."""
    text = _extract_text_pdfplumber(pdf_bytes)
    if len(text.strip()) < 40:
        alt = _extract_text_pypdf(pdf_bytes)
        if len(alt.strip()) > len(text.strip()):
            text = alt

    if len(text.strip()) < 40 and ocr_enabled:
        ocr_text = _extract_text_ocr(pdf_bytes)
        if len(ocr_text.strip()) > len(text.strip()):
            return ocr_text, True

    return text, False


def detect_merchant(text: str, filename: str = "") -> str:
    """Detect supermarket / merchant name from receipt text or filename."""
    lines = text.splitlines()
    # 1. Header lines (exclude VAT/tax lines so 'Netto / Brutto' never triggers 'Netto')
    header_lines = [ln for ln in lines[:18] if not VAT_CONTEXT_RE.search(ln)]
    header_sample = "\n".join(header_lines)

    for pattern, canonical in MERCHANT_PATTERNS:
        if re.search(pattern, header_sample, re.IGNORECASE):
            return canonical
    for ln in header_lines[:6]:
        if HEADER_NETTO_RE.match(ln):
            return "Netto"

    # 2. Filename check (e.g. "Kaufland_2026-12-10.pdf" or "netto_bon.pdf")
    if filename:
        for pattern, canonical in MERCHANT_PATTERNS:
            if re.search(pattern, filename, re.IGNORECASE):
                return canonical
        if re.search(r"\bnetto\b", filename, re.IGNORECASE):
            return "Netto"

    # 3. Full receipt text (excluding VAT lines)
    body_non_vat = "\n".join(ln for ln in lines if not VAT_CONTEXT_RE.search(ln))
    for pattern, canonical in MERCHANT_PATTERNS:
        if re.search(pattern, body_non_vat, re.IGNORECASE):
            return canonical

    # 4. Exclusive private-label / loyalty card signals (when top store logo is an image)
    for pattern, canonical in PRIVATE_LABEL_MERCHANT_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return canonical

    # 5. Fallback: first non-empty textual line that looks like a shop title
    for line in lines[:6]:
        clean = re.sub(r"\s+", " ", line).strip()
        if len(clean) >= 3 and not re.search(r"^\d+[\d\s.,:/-]+$", clean):
            if not re.search(r"(?i)(kassenbon|quittung|beleg|rechnung|ebon|datum)", clean):
                return clean[:48]
    return "Unbekannter Händler"


def detect_date_and_time(text: str, fallback_date: date | None = None) -> tuple[str, str]:
    """Detect receipt date (YYYY-MM-DD) and optional time (HH:MM)."""
    today = date.today()
    candidates: list[date] = []

    for match in DATE_DMY_RE.finditer(text):
        d, m, y = int(match.group("d")), int(match.group("m")), int(match.group("y"))
        if y < 100:
            y += 2000
        try:
            dt = date(y, m, d)
            if 2015 <= dt.year <= today.year + 1:
                candidates.append(dt)
        except ValueError:
            continue

    for match in DATE_YMD_RE.finditer(text):
        y, m, d = int(match.group("y")), int(match.group("m")), int(match.group("d"))
        try:
            dt = date(y, m, d)
            if 2015 <= dt.year <= today.year + 1:
                candidates.append(dt)
        except ValueError:
            continue

    chosen_date = candidates[0] if candidates else (fallback_date or today)
    time_match = TIME_RE.search(text)
    chosen_time = f"{time_match.group('h')}:{time_match.group('m')}" if time_match else ""
    return chosen_date.isoformat(), chosen_time


def detect_total(text: str) -> float | None:
    """Extract the stated total amount from the receipt text."""
    matches = list(TOTAL_LINE_RE.finditer(text))
    if not matches:
        return None
    # Prefer the last explicit SUMME / GESAMT / ZU ZAHLEN line
    for match in reversed(matches):
        try:
            val = _to_float(match.group("amount"))
            if val > 0:
                return round(val, 2)
        except ValueError:
            continue
    return None


def parse_receipt_text(
    text: str,
    filename: str = "",
    custom_rules: Iterable[CustomRule] = (),
    currency: str = "EUR",
    fallback_date: date | None = None,
    used_ocr: bool = False,
) -> ParsedReceipt:
    """Parse extracted text from a German supermarket receipt into structured items."""
    custom_rules_list = list(custom_rules)
    merchant = detect_merchant(text, filename=filename)
    receipt_date, receipt_time = detect_date_and_time(text, fallback_date=fallback_date)
    detected_total = detect_total(text)

    raw_lines = [re.sub(r"\s{2,}", "  ", ln.strip()) for ln in text.splitlines() if ln.strip()]

    items: list[ParsedItem] = []
    pending_qty: tuple[float, str, float] | None = None
    reached_summary = False

    for line in raw_lines:
        # Stop item scanning once we hit the receipt total block
        if SECTION_END_PATTERNS.match(line):
            # Only stop if we already collected at least one item or if it's clearly the summary
            if items:
                reached_summary = True
                break
            continue

        if reached_summary:
            break

        # Check for standalone quantity/weight detail line (e.g. "2 Stk x 1,49" or "0,540 kg x 2,99 EUR/kg")
        qty_match = QTY_DETAIL_RE.match(line)
        if qty_match:
            try:
                qty = _to_float(qty_match.group("qty"))
                unit_raw = (qty_match.group("unit") or qty_match.group("per_unit") or "Stk").rstrip(".")
                unit = "Stk" if unit_raw.lower() in {"x", "*", "st", "stk", ""} else unit_raw.lower()
                unit_price = _to_float(qty_match.group("unit_price"))
                line_total_str = qty_match.group("line_total")

                # If previous line was an item whose total matches qty*unit_price (e.g. LIDL/REWE format:
                #   "MILBONA MILCH"
                #   "2 x 1,09      2,18 B"  OR  "MILBONA MILCH   2,18 B" followed by "2 Stk x 1,09")
                if items and abs(items[-1].total_price - round(qty * unit_price, 2)) <= 0.03:
                    items[-1].quantity = qty
                    items[-1].unit = unit
                    items[-1].unit_price = round(unit_price, 2)
                elif line_total_str is not None and items and items[-1].total_price == 0.0:
                    lt = _to_float(line_total_str.rstrip("-"))
                    if line_total_str.endswith("-"):
                        lt = -abs(lt)
                    items[-1].quantity = qty
                    items[-1].unit = unit
                    items[-1].unit_price = round(unit_price, 2)
                    items[-1].total_price = round(lt, 2)
                else:
                    pending_qty = (qty, unit, round(unit_price, 2))
                continue
            except ValueError:
                pass

        if NON_ITEM_PATTERNS.match(line):
            pending_qty = None
            continue

        # Match standard item line ending with price
        price_match = PRICE_LINE_RE.match(line)
        if not price_match:
            # Some receipts (like REWE/LIDL multi-line items) put item name on line 1,
            # and "2 Stk x 1,49     2,98 B" on line 2. Detect name-only candidate if next line has qty+total.
            continue

        raw_name = re.sub(r"\s+", " ", price_match.group("name")).strip(" .:-")
        if not raw_name or len(raw_name) < 2:
            continue
        if NON_ITEM_PATTERNS.match(raw_name):
            continue
        # Skip pure numeric/date/phone strings accidentally matched
        if re.fullmatch(r"[\d\s.,:/-]+", raw_name):
            continue

        try:
            price_val = _to_float(price_match.group("amount"))
        except ValueError:
            continue

        is_negative = bool(price_match.group("sign") or price_match.group("trail_minus"))
        if is_negative:
            price_val = -abs(price_val)
        price_val = round(price_val, 2)

        # Sanity bound against absurd numbers (like customer IDs parsed as prices)
        if abs(price_val) > 5000:
            continue

        tax_class = (price_match.group("tax") or "").strip()

        qty = 1.0
        unit = "Stk"
        unit_price = price_val

        # Apply pending quantity line (when qty line preceded the item)
        if pending_qty is not None:
            p_qty, p_unit, p_up = pending_qty
            if abs(round(p_qty * p_up, 2) - abs(price_val)) <= 0.05:
                qty, unit, unit_price = p_qty, p_unit, p_up
            pending_qty = None
        else:
            # Check inline quantity prefix like "2x BREZEL"
            iq = INLINE_QTY_RE.match(raw_name)
            if iq:
                qty_int = int(iq.group("qty"))
                if 1 <= qty_int <= 99:
                    qty = float(qty_int)
                    raw_name = iq.group("rest").strip()
                    unit_price = round(price_val / qty, 2)
            else:
                # Check EDEKA App inline suffix like "Bio E.Haferflocken 0,85 € x 2"
                su = INLINE_UNIT_QTY_SUFFIX_RE.match(raw_name)
                if su:
                    try:
                        s_qty = _to_float(su.group("qty"))
                        s_up = _to_float(su.group("unit_price"))
                        if s_qty > 0 and abs(round(s_qty * s_up, 2) - abs(price_val)) <= 0.05:
                            qty = s_qty
                            unit_price = round(s_up, 2)
                            raw_name = su.group("rest").strip(" .:-")
                    except ValueError:
                        pass

        is_deposit = bool(DEPOSIT_RE.search(raw_name))
        is_discount = bool(DISCOUNT_RE.search(raw_name)) or (price_val < 0 and not is_deposit)

        category, product_group = categorize_item(
            raw_name,
            custom_rules=custom_rules_list,
            is_deposit=is_deposit,
            is_discount=is_discount,
        )

        items.append(
            ParsedItem(
                raw_name=raw_name,
                product_group=product_group,
                category=category,
                quantity=qty,
                unit=unit,
                unit_price=unit_price,
                total_price=price_val,
                tax_class=tax_class,
                is_deposit=is_deposit,
                is_discount=is_discount,
            )
        )

    # Second pass: catch REWE/LIDL style 2-line items where line 1 is product name (no price)
    # and line 2 is "2 Stk x 1,49     2,98 B"
    if len(raw_lines) >= 2:
        items_by_sig = {(it.raw_name, it.total_price) for it in items}
        extra_items: list[ParsedItem] = []
        for idx in range(1, len(raw_lines)):
            curr = raw_lines[idx]
            prev = raw_lines[idx - 1]
            if SECTION_END_PATTERNS.match(curr):
                break
            qm = QTY_DETAIL_RE.match(curr)
            if not qm or not qm.group("line_total"):
                continue
            if PRICE_LINE_RE.match(prev) or NON_ITEM_PATTERNS.match(prev) or QTY_DETAIL_RE.match(prev):
                continue
            name_clean = re.sub(r"\s+", " ", prev).strip(" .:-")
            if len(name_clean) < 2 or re.fullmatch(r"[\d\s.,:/-]+", name_clean):
                continue
            lt_raw = qm.group("line_total")
            lt = _to_float(lt_raw.rstrip("-"))
            if lt_raw.endswith("-"):
                lt = -abs(lt)
            lt = round(lt, 2)
            if (name_clean, lt) in items_by_sig:
                continue
            qty = _to_float(qm.group("qty"))
            unit_raw = (qm.group("unit") or qm.group("per_unit") or "Stk").rstrip(".")
            unit = "Stk" if unit_raw.lower() in {"x", "*", "st", "stk", ""} else unit_raw.lower()
            up = round(_to_float(qm.group("unit_price")), 2)
            is_deposit = bool(DEPOSIT_RE.search(name_clean))
            is_discount = bool(DISCOUNT_RE.search(name_clean)) or (lt < 0 and not is_deposit)
            cat, grp = categorize_item(
                name_clean,
                custom_rules=custom_rules_list,
                is_deposit=is_deposit,
                is_discount=is_discount,
            )
            extra_items.append(
                ParsedItem(
                    raw_name=name_clean,
                    product_group=grp,
                    category=cat,
                    quantity=qty,
                    unit=unit,
                    unit_price=up,
                    total_price=lt,
                    is_deposit=is_deposit,
                    is_discount=is_discount,
                )
            )
        if extra_items:
            items.extend(extra_items)

    items_sum = round(sum(it.total_price for it in items), 2)
    warnings: list[str] = []

    if detected_total is not None:
        total_amount = detected_total
    else:
        total_amount = max(items_sum, 0.0)
        if items:
            warnings.append("Gesamtsumme nicht explizit gefunden – aus Einzelpositionen berechnet.")

    # Compute confidence score (0.0 .. 1.0)
    if not items:
        confidence = 0.15 if detected_total else 0.05
        warnings.append("Keine Einzelartikel erkannt.")
    elif detected_total is not None and detected_total > 0:
        diff = abs(items_sum - detected_total)
        ratio = diff / detected_total
        if diff <= 0.05:
            confidence = 0.98
        elif ratio <= 0.05:
            confidence = 0.88
            warnings.append(
                f"Kleine Rundungs-/Positionsabweichung: Positionen {items_sum:.2f} {currency} vs. Bon {detected_total:.2f} {currency}."
            )
        elif ratio <= 0.20:
            confidence = 0.65
            warnings.append(
                f"Positions-Summe ({items_sum:.2f} {currency}) weicht von Bon-Summe ({detected_total:.2f} {currency}) ab."
            )
        else:
            confidence = 0.40
            warnings.append(
                f"Größere Abweichung: Positionen {items_sum:.2f} {currency} vs. Bon {detected_total:.2f} {currency}."
            )
    else:
        confidence = 0.72

    if used_ocr:
        confidence = round(max(0.1, confidence - 0.08), 2)

    return ParsedReceipt(
        merchant=merchant,
        receipt_date=receipt_date,
        receipt_time=receipt_time,
        total_amount=round(total_amount, 2),
        currency=currency,
        items=items,
        raw_text=text,
        parser_used="local+ocr" if used_ocr else "local",
        confidence=round(confidence, 2),
        warnings=warnings,
    )


def parse_pdf_receipt(
    pdf_bytes: bytes,
    filename: str = "",
    custom_rules: Iterable[CustomRule] = (),
    ocr_enabled: bool = True,
    currency: str = "EUR",
    fallback_date: date | None = None,
) -> ParsedReceipt:
    """Extract text (with optional OCR) from a PDF receipt and parse it."""
    text, used_ocr = extract_pdf_text(pdf_bytes, ocr_enabled=ocr_enabled)
    return parse_receipt_text(
        text=text,
        filename=filename,
        custom_rules=custom_rules,
        currency=currency,
        fallback_date=fallback_date,
        used_ocr=used_ocr,
    )
