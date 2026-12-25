"""SQLite persistence layer for receipts, line items, custom rules, and sync history."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.categorizer import CustomRule
from app.parser import ParsedItem, ParsedReceipt


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS receipts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_hash TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL,
    source_ref TEXT DEFAULT '',
    filename TEXT NOT NULL,
    pdf_path TEXT DEFAULT '',
    merchant TEXT NOT NULL,
    receipt_date TEXT NOT NULL,
    receipt_time TEXT DEFAULT '',
    total_amount REAL NOT NULL DEFAULT 0.0,
    currency TEXT NOT NULL DEFAULT 'EUR',
    parser_used TEXT NOT NULL DEFAULT 'local',
    confidence REAL NOT NULL DEFAULT 0.0,
    warnings_json TEXT DEFAULT '[]',
    raw_text TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_receipts_date ON receipts(receipt_date);
CREATE INDEX IF NOT EXISTS idx_receipts_merchant ON receipts(merchant);

CREATE TABLE IF NOT EXISTS receipt_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_id INTEGER NOT NULL REFERENCES receipts(id) ON DELETE CASCADE,
    raw_name TEXT NOT NULL,
    product_group TEXT NOT NULL,
    category TEXT NOT NULL,
    quantity REAL NOT NULL DEFAULT 1.0,
    unit TEXT NOT NULL DEFAULT 'Stk',
    unit_price REAL NOT NULL DEFAULT 0.0,
    total_price REAL NOT NULL DEFAULT 0.0,
    tax_class TEXT DEFAULT '',
    is_deposit INTEGER NOT NULL DEFAULT 0,
    is_discount INTEGER NOT NULL DEFAULT 0,
    manual_override INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_items_receipt ON receipt_items(receipt_id);
CREATE INDEX IF NOT EXISTS idx_items_category ON receipt_items(category);
CREATE INDEX IF NOT EXISTS idx_items_group ON receipt_items(product_group);

CREATE TABLE IF NOT EXISTS custom_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pattern TEXT NOT NULL,
    match_type TEXT NOT NULL DEFAULT 'contains',
    category TEXT NOT NULL,
    product_group TEXT NOT NULL DEFAULT '',
    priority INTEGER NOT NULL DEFAULT 100,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT DEFAULT '',
    trigger TEXT NOT NULL DEFAULT 'manual',
    status TEXT NOT NULL DEFAULT 'running',
    imap_found INTEGER NOT NULL DEFAULT 0,
    folder_found INTEGER NOT NULL DEFAULT 0,
    imported_count INTEGER NOT NULL DEFAULT 0,
    skipped_duplicates INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0,
    message TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS ui_preferences (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    # --- Receipts ---

    def receipt_exists_by_hash(self, file_hash: str) -> bool:
        with self.connect() as conn:
            row = conn.execute("SELECT 1 FROM receipts WHERE file_hash = ?", (file_hash,)).fetchone()
            return row is not None

    def save_receipt(
        self,
        parsed: ParsedReceipt,
        file_hash: str,
        source: str,
        filename: str,
        pdf_path: str = "",
        source_ref: str = "",
    ) -> int:
        now = _utcnow()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO receipts (
                    file_hash, source, source_ref, filename, pdf_path,
                    merchant, receipt_date, receipt_time, total_amount,
                    currency, parser_used, confidence, warnings_json,
                    raw_text, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    file_hash,
                    source,
                    source_ref,
                    filename,
                    pdf_path,
                    parsed.merchant,
                    parsed.receipt_date,
                    parsed.receipt_time,
                    round(parsed.total_amount, 2),
                    parsed.currency,
                    parsed.parser_used,
                    round(parsed.confidence, 2),
                    json.dumps(parsed.warnings, ensure_ascii=False),
                    parsed.raw_text,
                    now,
                    now,
                ),
            )
            receipt_id = int(cur.lastrowid)
            self._insert_items(conn, receipt_id, parsed.items)
            return receipt_id

    def replace_receipt_parse(self, receipt_id: int, parsed: ParsedReceipt) -> None:
        now = _utcnow()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE receipts
                SET merchant = ?, receipt_date = ?, receipt_time = ?,
                    total_amount = ?, parser_used = ?, confidence = ?,
                    warnings_json = ?, raw_text = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    parsed.merchant,
                    parsed.receipt_date,
                    parsed.receipt_time,
                    round(parsed.total_amount, 2),
                    parsed.parser_used,
                    round(parsed.confidence, 2),
                    json.dumps(parsed.warnings, ensure_ascii=False),
                    parsed.raw_text,
                    now,
                    receipt_id,
                ),
            )
            conn.execute("DELETE FROM receipt_items WHERE receipt_id = ?", (receipt_id,))
            self._insert_items(conn, receipt_id, parsed.items)

    def _insert_items(self, conn: sqlite3.Connection, receipt_id: int, items: list[ParsedItem]) -> None:
        conn.executemany(
            """
            INSERT INTO receipt_items (
                receipt_id, raw_name, product_group, category,
                quantity, unit, unit_price, total_price,
                tax_class, is_deposit, is_discount, manual_override
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            [
                (
                    receipt_id,
                    it.raw_name,
                    it.product_group,
                    it.category,
                    round(it.quantity, 3),
                    it.unit,
                    round(it.unit_price, 2),
                    round(it.total_price, 2),
                    it.tax_class,
                    1 if it.is_deposit else 0,
                    1 if it.is_discount else 0,
                )
                for it in items
            ],
        )

    def list_receipts(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        merchant: str | None = None,
        search: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses = ["1=1"]
        params: list[Any] = []
        if start_date:
            clauses.append("r.receipt_date >= ?")
            params.append(start_date)
        if end_date:
            clauses.append("r.receipt_date <= ?")
            params.append(end_date)
        if merchant:
            clauses.append("r.merchant = ?")
            params.append(merchant)
        if search:
            clauses.append(
                "(LOWER(r.merchant) LIKE ? OR LOWER(r.filename) LIKE ? OR EXISTS ("
                "SELECT 1 FROM receipt_items ri WHERE ri.receipt_id = r.id "
                "AND (LOWER(ri.raw_name) LIKE ? OR LOWER(ri.product_group) LIKE ? OR LOWER(ri.category) LIKE ?)))"
            )
            like = f"%{search.lower()}%"
            params.extend([like, like, like, like, like])

        sql = f"""
            SELECT r.*,
                   COUNT(ri.id) AS item_count
            FROM receipts r
            LEFT JOIN receipt_items ri ON ri.receipt_id = r.id
            WHERE {' AND '.join(clauses)}
            GROUP BY r.id
            ORDER BY r.receipt_date DESC, r.id DESC
            LIMIT ?
        """
        params.append(limit)
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            result = []
            for row in rows:
                d = dict(row)
                d["warnings"] = json.loads(d.pop("warnings_json") or "[]")
                d.pop("raw_text", None)
                result.append(d)
            return result

    def get_receipt(self, receipt_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["warnings"] = json.loads(d.pop("warnings_json") or "[]")
            items = conn.execute(
                "SELECT * FROM receipt_items WHERE receipt_id = ? ORDER BY id ASC",
                (receipt_id,),
            ).fetchall()
            d["items"] = [dict(i) for i in items]
            return d

    def update_receipt(
        self,
        receipt_id: int,
        merchant: str | None = None,
        receipt_date: str | None = None,
        total_amount: float | None = None,
    ) -> bool:
        updates = []
        params: list[Any] = []
        if merchant is not None:
            updates.append("merchant = ?")
            params.append(merchant.strip())
        if receipt_date is not None:
            updates.append("receipt_date = ?")
            params.append(receipt_date.strip())
        if total_amount is not None:
            updates.append("total_amount = ?")
            params.append(round(float(total_amount), 2))
        if not updates:
            return False
        updates.append("updated_at = ?")
        params.append(_utcnow())
        params.append(receipt_id)
        with self.connect() as conn:
            cur = conn.execute(f"UPDATE receipts SET {', '.join(updates)} WHERE id = ?", params)
            return cur.rowcount > 0

    def delete_receipt(self, receipt_id: int) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT pdf_path FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
            if not row:
                return None
            pdf_path = row["pdf_path"]
            conn.execute("DELETE FROM receipts WHERE id = ?", (receipt_id,))
            return pdf_path

    # --- Items ---

    def update_item(
        self,
        item_id: int,
        product_group: str | None = None,
        category: str | None = None,
        quantity: float | None = None,
        total_price: float | None = None,
        raw_name: str | None = None,
    ) -> dict[str, Any] | None:
        updates = ["manual_override = 1"]
        params: list[Any] = []
        if raw_name is not None:
            updates.append("raw_name = ?")
            params.append(raw_name.strip())
        if product_group is not None:
            updates.append("product_group = ?")
            params.append(product_group.strip())
        if category is not None:
            updates.append("category = ?")
            params.append(category.strip())
        if quantity is not None:
            updates.append("quantity = ?")
            params.append(round(float(quantity), 3))
        if total_price is not None:
            updates.append("total_price = ?")
            params.append(round(float(total_price), 2))
        params.append(item_id)
        with self.connect() as conn:
            conn.execute(f"UPDATE receipt_items SET {', '.join(updates)} WHERE id = ?", params)
            row = conn.execute("SELECT * FROM receipt_items WHERE id = ?", (item_id,)).fetchone()
            return dict(row) if row else None

    def get_all_items_with_receipts(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        merchant: str | None = None,
        category: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["1=1"]
        params: list[Any] = []
        if start_date:
            clauses.append("r.receipt_date >= ?")
            params.append(start_date)
        if end_date:
            clauses.append("r.receipt_date <= ?")
            params.append(end_date)
        if merchant:
            clauses.append("r.merchant = ?")
            params.append(merchant)
        if category:
            clauses.append("ri.category = ?")
            params.append(category)

        sql = f"""
            SELECT ri.*,
                   r.merchant,
                   r.receipt_date,
                   r.receipt_time,
                   r.currency
            FROM receipt_items ri
            JOIN receipts r ON r.id = ri.receipt_id
            WHERE {' AND '.join(clauses)}
            ORDER BY r.receipt_date DESC, ri.id ASC
        """
        with self.connect() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    # --- Custom rules ---

    def list_rules(self) -> list[CustomRule]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, pattern, match_type, category, product_group, priority "
                "FROM custom_rules ORDER BY priority DESC, id ASC"
            ).fetchall()
            return [
                CustomRule(
                    id=int(r["id"]),
                    pattern=r["pattern"],
                    match_type=r["match_type"],
                    category=r["category"],
                    product_group=r["product_group"],
                    priority=int(r["priority"]),
                )
                for r in rows
            ]

    def add_rule(
        self,
        pattern: str,
        category: str,
        product_group: str = "",
        match_type: str = "contains",
        priority: int = 100,
    ) -> int:
        pat = pattern.strip()
        cat = category.strip()
        grp = product_group.strip()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT id FROM custom_rules WHERE LOWER(pattern) = LOWER(?) AND match_type = ?",
                (pat, match_type),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE custom_rules
                    SET category = ?, product_group = ?, priority = ?
                    WHERE id = ?
                    """,
                    (cat, grp, int(priority), int(existing["id"])),
                )
                return int(existing["id"])
            cur = conn.execute(
                """
                INSERT INTO custom_rules (pattern, match_type, category, product_group, priority, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (pat, match_type, cat, grp, int(priority), _utcnow()),
            )
            return int(cur.lastrowid)

    def delete_rule(self, rule_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM custom_rules WHERE id = ?", (rule_id,))
            return cur.rowcount > 0

    def reapply_all_rules(self, include_manual_overrides: bool = False) -> int:
        from app.categorizer import categorize_item

        rules = self.list_rules()
        updated = 0
        with self.connect() as conn:
            where = "" if include_manual_overrides else "WHERE manual_override = 0"
            rows = conn.execute(
                f"SELECT id, raw_name, product_group, category, is_deposit, is_discount FROM receipt_items {where}"
            ).fetchall()
            for r in rows:
                new_cat, new_grp = categorize_item(
                    r["raw_name"],
                    custom_rules=rules,
                    is_deposit=bool(r["is_deposit"]),
                    is_discount=bool(r["is_discount"]),
                )
                if new_cat != r["category"] or new_grp != r["product_group"]:
                    conn.execute(
                        "UPDATE receipt_items SET category = ?, product_group = ? WHERE id = ?",
                        (new_cat, new_grp, r["id"]),
                    )
                    updated += 1
        return updated

    # --- Sync Logs ---

    def start_sync_log(self, trigger: str) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO sync_logs (started_at, trigger, status) VALUES (?, ?, 'running')",
                (_utcnow(), trigger),
            )
            return int(cur.lastrowid)

    def finish_sync_log(
        self,
        log_id: int,
        status: str,
        imap_found: int = 0,
        folder_found: int = 0,
        imported_count: int = 0,
        skipped_duplicates: int = 0,
        error_count: int = 0,
        message: str = "",
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE sync_logs
                SET finished_at = ?, status = ?, imap_found = ?, folder_found = ?,
                    imported_count = ?, skipped_duplicates = ?, error_count = ?, message = ?
                WHERE id = ?
                """,
                (
                    _utcnow(),
                    status,
                    imap_found,
                    folder_found,
                    imported_count,
                    skipped_duplicates,
                    error_count,
                    message,
                    log_id,
                ),
            )

    def list_sync_logs(self, limit: int = 25) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM sync_logs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    # --- UI Preferences ---

    def get_ui_preferences(self) -> dict[str, str]:
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value FROM ui_preferences").fetchall()
            return {str(r["key"]): str(r["value"]) for r in rows}

    def save_ui_preferences(self, prefs: dict[str, str]) -> dict[str, str]:
        now = _utcnow()
        with self.connect() as conn:
            for key, value in prefs.items():
                conn.execute(
                    """
                    INSERT INTO ui_preferences (key, value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                    """,
                    (str(key), str(value), now),
                )
        return self.get_ui_preferences()
