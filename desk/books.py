"""The company's records: vendors, orders, receipts, invoices, past decisions and the run history."""

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS vendors (id TEXT PRIMARY KEY, name TEXT NOT NULL, bank_account TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY, vendor TEXT NOT NULL REFERENCES vendors (id),
    item TEXT NOT NULL, quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_cents INTEGER NOT NULL CHECK (unit_cents > 0)
);
CREATE TABLE IF NOT EXISTS receipts (
    id INTEGER PRIMARY KEY, purchase_order TEXT NOT NULL REFERENCES orders (id), quantity INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS invoices (
    id TEXT PRIMARY KEY, vendor TEXT NOT NULL REFERENCES vendors (id), vendor_number TEXT NOT NULL,
    purchase_order TEXT NOT NULL, quantity INTEGER NOT NULL, unit_cents INTEGER NOT NULL,
    bank_account TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'open',
    received INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY, invoice TEXT NOT NULL UNIQUE REFERENCES invoices (id), vendor TEXT NOT NULL,
    codes TEXT NOT NULL,
    proposed TEXT NOT NULL, action TEXT NOT NULL, person TEXT NOT NULL, reason TEXT NOT NULL, decided_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, invoice TEXT NOT NULL, agent TEXT NOT NULL, event TEXT NOT NULL,
    detail TEXT NOT NULL, ms INTEGER NOT NULL, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_invoice ON events (invoice);
"""


class Books:
    def __init__(self, path: Path | str) -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()  # agents run in parallel threads and share this connection
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)

    def rows(self, sql: str, *values) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, values)]

    def one(self, sql: str, *values) -> dict | None:
        return next(iter(self.rows(sql, *values)), None)

    def write(self, sql: str, *values) -> int:
        with self._lock, self._db:
            return self._db.execute(sql, values).rowcount

    def invoice(self, invoice_id: str) -> dict:
        found = self.one(
            "SELECT i.*, v.name AS vendor_name FROM invoices i JOIN vendors v ON v.id = i.vendor WHERE i.id = ?",
            invoice_id,
        )
        if not found:
            raise KeyError(f"There is no invoice {invoice_id}.")
        return found

    def log(self, invoice: str, agent: str, event: str, detail: str = "", ms: int = 0) -> None:
        self.write(
            "INSERT INTO events (invoice, agent, event, detail, ms, at) VALUES (?, ?, ?, ?, ?, ?)",
            invoice, agent, event, detail[:500], ms, now(),
        )  # fmt: skip

    def decide(self, invoice: dict, codes: list[str], proposed: str, action: str, person: str, reason: str) -> bool:
        """Close the invoice once. Returns False if somebody already did."""
        with self._lock, self._db:
            sql = "UPDATE invoices SET status = ? WHERE id = ? AND status = 'open'"
            if not self._db.execute(sql, (action, invoice["id"])).rowcount:
                return False
            self._db.execute(
                """INSERT INTO decisions (invoice, vendor, codes, proposed, action, person, reason, decided_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (invoice["id"], invoice["vendor"], json.dumps(sorted(codes)), proposed, action, person, reason, now()),
            )
        return True


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
