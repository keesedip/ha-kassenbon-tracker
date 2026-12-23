"""Optional hybrid AI receipt extraction and categorization (Gemini, OpenAI, Ollama)."""

from __future__ import annotations

import json
import logging
import re
from typing import Iterable

import httpx

from app.categorizer import DEFAULT_CATEGORIES, CustomRule, categorize_item
from app.config import AppConfig
from app.parser import ParsedItem, ParsedReceipt

logger = logging.getLogger(__name__)

ALLOWED_CATEGORIES = [c.name for c in DEFAULT_CATEGORIES]

SYSTEM_PROMPT = f"""Du bist ein präziser Parser für deutsche Kassenbons.
Extrahiere alle Einkaufsdaten aus dem Kassenbon-Text als reines JSON-Objekt (ohne Markdown-Codeblöcke).

Erlaubte Kategorien (wähle exakt einen dieser Namen):
{json.dumps(ALLOWED_CATEGORIES, ensure_ascii=False)}

JSON-Format:
{{
  "merchant": "Supermarktname (z. B. REWE, EDEKA, LIDL, ALDI Süd, dm, Rossmann, Kaufland)",
  "receipt_date": "YYYY-MM-DD",
  "receipt_time": "HH:MM oder leer",
  "total_amount": 12.34,
  "items": [
    {{
      "raw_name": "Original-Artikelname vom Bon",
      "product_group": "Kurze normalisierte Produktgruppe (z. B. Milch, Bananen, Käse, Brot, Kaffee)",
      "category": "Eine der erlaubten Kategorien",
      "quantity": 1.0,
      "unit": "Stk oder kg oder l",
      "unit_price": 1.99,
      "total_price": 1.99,
      "is_deposit": false,
      "is_discount": false
    }}
  ]
}}

Regeln:
- Ignoriere Zahlungszeilen (EC-Karte, Bar, Rückgeld), MwSt-Tabellen, TSE-Daten und Fußzeilen.
- Pfand/Leergut als is_deposit=true und Kategorie "Pfand & Leergut" (Leergutrückgabe mit negativem total_price).
- Rabatte/Coupons als is_discount=true mit negativem total_price und Kategorie "Rabatte & Coupons".
- Alle Beträge als Dezimalzahl mit Punkt (z. B. 1.99, nicht "1,99").
"""


def should_invoke_ai(config: AppConfig, local_result: ParsedReceipt) -> bool:
    """Decide whether hybrid AI should refine or replace the local parser result."""
    if config.ai_provider == "none":
        return False
    if config.ai_provider in {"gemini", "openai"} and not config.ai_api_key:
        return False
    if not local_result.raw_text.strip():
        return False

    if config.ai_mode == "always":
        return True

    # Fallback mode: invoke AI if confidence is low, no items were found, or many items fell into "Sonstiges"
    if not local_result.items or local_result.confidence < 0.78:
        return True
    unknown_count = sum(1 for item in local_result.items if item.category == "Sonstiges")
    if len(local_result.items) >= 3 and (unknown_count / len(local_result.items)) > 0.35:
        return True
    return False


def _extract_json_block(text: str) -> dict:
    cleaned = text.strip()
    # Strip ```json ... ``` fences if present
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        brace = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if brace:
            cleaned = brace.group(0)
    return json.loads(cleaned)


def _call_gemini(config: AppConfig, receipt_text: str) -> dict:
    model = config.ai_model or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": f"{SYSTEM_PROMPT}\n\nKassenbon-Text:\n{receipt_text[:14000]}"}
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    with httpx.Client(timeout=45.0) as client:
        resp = client.post(url, params={"key": config.ai_api_key}, json=payload)
        resp.raise_for_status()
        data = resp.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return _extract_json_block(text)


def _call_openai(config: AppConfig, receipt_text: str) -> dict:
    base_url = (config.ai_base_url or "https://api.openai.com/v1").rstrip("/")
    if not base_url.endswith("/v1") and "openai.com" in base_url:
        base_url = f"{base_url}/v1"
    url = f"{base_url}/chat/completions"
    model = config.ai_model or "gpt-4o-mini"
    payload = {
        "model": model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Kassenbon-Text:\n{receipt_text[:14000]}"},
        ],
    }
    headers = {"Authorization": f"Bearer {config.ai_api_key}"}
    with httpx.Client(timeout=45.0) as client:
        resp = client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
    text = data["choices"][0]["message"]["content"]
    return _extract_json_block(text)


def _call_ollama(config: AppConfig, receipt_text: str) -> dict:
    base_url = (config.ai_base_url or "http://localhost:11434").rstrip("/")
    url = f"{base_url}/api/chat"
    model = config.ai_model or "llama3.2"
    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Kassenbon-Text:\n{receipt_text[:14000]}"},
        ],
    }
    with httpx.Client(timeout=90.0) as client:
        resp = client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
    text = data["message"]["content"]
    return _extract_json_block(text)


def enhance_with_ai(
    config: AppConfig,
    local_result: ParsedReceipt,
    custom_rules: Iterable[CustomRule] = (),
) -> ParsedReceipt:
    """Optionally enhance a locally parsed receipt using the configured AI provider."""
    if not should_invoke_ai(config, local_result):
        return local_result

    try:
        if config.ai_provider == "gemini":
            data = _call_gemini(config, local_result.raw_text)
        elif config.ai_provider == "openai":
            data = _call_openai(config, local_result.raw_text)
        elif config.ai_provider == "ollama":
            data = _call_ollama(config, local_result.raw_text)
        else:
            return local_result
    except Exception as exc:
        logger.warning("AI enhancement (%s) failed, keeping local parse: %s", config.ai_provider, exc)
        local_result.warnings.append(f"KI-Fallback fehlgeschlagen ({config.ai_provider}): {exc}")
        return local_result

    custom_rules_list = list(custom_rules)
    ai_items: list[ParsedItem] = []
    for raw_item in data.get("items", []):
        raw_name = str(raw_item.get("raw_name") or "").strip()
        if not raw_name:
            continue
        is_deposit = bool(raw_item.get("is_deposit", False))
        is_discount = bool(raw_item.get("is_discount", False))
        ai_cat = str(raw_item.get("category") or "Sonstiges").strip()
        if ai_cat not in ALLOWED_CATEGORIES:
            ai_cat = "Sonstiges"
        ai_group = str(raw_item.get("product_group") or raw_name).strip()

        # Respect user's explicit custom rules even when AI is enabled
        if custom_rules_list:
            rule_cat, rule_group = categorize_item(
                raw_name,
                custom_rules=custom_rules_list,
                is_deposit=is_deposit,
                is_discount=is_discount,
            )
            # Only override AI if an explicit custom rule matched
            for rule in custom_rules_list:
                pat = rule.pattern.strip().lower()
                if not pat:
                    continue
                if (rule.match_type == "exact" and raw_name.lower() == pat) or (
                    rule.match_type == "contains" and pat in raw_name.lower()
                ):
                    ai_cat, ai_group = rule_cat, rule_group
                    break

        try:
            qty = float(raw_item.get("quantity") or 1.0)
            total_price = round(float(raw_item.get("total_price") or 0.0), 2)
            unit_price = round(float(raw_item.get("unit_price") or (total_price / qty if qty else total_price)), 2)
        except (TypeError, ValueError):
            continue

        ai_items.append(
            ParsedItem(
                raw_name=raw_name,
                product_group=ai_group,
                category=ai_cat,
                quantity=qty,
                unit=str(raw_item.get("unit") or "Stk"),
                unit_price=unit_price,
                total_price=total_price,
                is_deposit=is_deposit,
                is_discount=is_discount,
            )
        )

    if not ai_items:
        return local_result

    merchant = str(data.get("merchant") or local_result.merchant).strip() or local_result.merchant
    receipt_date = str(data.get("receipt_date") or local_result.receipt_date).strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", receipt_date):
        receipt_date = local_result.receipt_date
    receipt_time = str(data.get("receipt_time") or local_result.receipt_time).strip()

    try:
        total_amount = round(float(data.get("total_amount") or local_result.total_amount), 2)
    except (TypeError, ValueError):
        total_amount = local_result.total_amount

    items_sum = round(sum(i.total_price for i in ai_items), 2)
    if total_amount <= 0:
        total_amount = max(items_sum, 0.0)

    diff = abs(items_sum - total_amount)
    confidence = 0.96 if diff <= 0.05 else (0.88 if total_amount and diff / total_amount <= 0.08 else 0.78)

    return ParsedReceipt(
        merchant=merchant,
        receipt_date=receipt_date,
        receipt_time=receipt_time,
        total_amount=total_amount,
        currency=local_result.currency,
        items=ai_items,
        raw_text=local_result.raw_text,
        parser_used=f"hybrid:{config.ai_provider}",
        confidence=confidence,
        warnings=[],
    )
