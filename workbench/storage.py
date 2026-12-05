"""CSV validation, immutable input snapshots and transactional decision records."""

import csv
import hashlib
import io
import json
import re
import sqlite3
from dataclasses import asdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from .domain import (
    PAYMENTS,
    PRODUCTS,
    RECEIPTS,
    Assumptions,
    CashEvent,
    Dataset,
    Operation,
    Treasury,
    assess,
    total,
)

SHEETS = {
    "operations": "row_id,period,basis,product,tonnes,net_price_usd_t,material_usd_t,energy_usd_t,conversion_usd_t",
    "treasury": "row_id,period,currency,budget_fixed_usd,actual_fixed_usd,opening_cash_usd,opening_ar_usd,cash_floor_usd,order_id,order_product,delivery_date,order_tonnes,order_price_usd_t,order_cost_usd_t,cash_discount_pct,credit_days",
    "ledger": "row_id,date,category,amount_usd",
}
SCENARIO_FIELDS = ("price", "cost", "discount", "credit_days", "floor")
MAX_CSV_BYTES = 192_000
MAX_VALUE = Decimal(1000000000)
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}")
MODEL_VERSION = "1.0"


class ValidationError(ValueError):
    """Report an invalid input at its source."""


def number(raw, label, maximum=MAX_VALUE, *, places=2):
    if not re.fullmatch(
        rf"[0-9]{{1,10}}(?:\.[0-9]{{1,{places}}})?" if places else r"[0-9]{1,10}", raw
    ):
        raise ValidationError(
            f"{label} needs a nonnegative number with at most {places} decimal places."
        )
    value = Decimal(raw)
    if value > maximum:
        raise ValidationError(f"{label} must be at most {maximum:,}.")
    return value


def scenario(form):
    return Assumptions(
        number(form["price"], "Order price per tonne"),
        number(form["cost"], "Order cash cost per tonne"),
        number(form["discount"], "Pay-on-delivery discount", 100),
        int(number(form["credit_days"], "Credit days", 90, places=0)),
        number(form["floor"], "Cash floor"),
    )


def normalized_assumptions(assumptions):
    return {
        name: format(value.normalize(), "f") if isinstance(value, Decimal) else str(value)
        for name, value in asdict(assumptions).items()
    }


def iso_day(raw, label):
    try:
        value = date.fromisoformat(raw)
    except ValueError:
        raise ValidationError(f"{label} needs a YYYY-MM-DD date.") from None
    if value.isoformat() != raw:
        raise ValidationError(f"{label} needs a YYYY-MM-DD date.")
    return value


def rows(content, name):
    if len(content) > MAX_CSV_BYTES:
        raise ValidationError(f"{name}.csv exceeds {MAX_CSV_BYTES:,} bytes.")
    try:
        reader = csv.reader(
            io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True
        )
        headers = SHEETS[name].split(",")
        if next(reader, None) != headers:
            raise ValidationError(f"{name}.csv header must be {SHEETS[name]}.")
        for record in reader:
            if len(record) != len(headers) or any(not item.strip() for item in record):
                raise ValidationError(
                    f"{name}.csv line {reader.line_num} has a missing or extra field."
                )
            yield dict(zip(headers, (item.strip() for item in record), strict=True))
    except (UnicodeDecodeError, csv.Error):
        raise ValidationError(f"{name}.csv must be valid UTF-8 CSV.") from None


def load_dataset(sources):
    ids = set()

    def claim(value, label):
        if not ID.fullmatch(value) or value in ids:
            raise ValidationError(
                f"{label} needs a unique alphanumeric ID, with optional hyphens or underscores."
            )
        ids.add(value)
        return value

    tr_rows = list(rows(sources["treasury"], "treasury"))
    if len(tr_rows) != 1:
        raise ValidationError("treasury.csv needs exactly one row.")
    tr = tr_rows[0]
    row_id = claim(tr["row_id"], "Treasury row")
    order_id = claim(tr["order_id"], "Order")
    period = tr["period"]
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", period):
        raise ValidationError(f"{row_id} period needs YYYY-MM between 2000 and 2099.")
    if tr["currency"] != "USD" or tr["order_product"] not in PRODUCTS:
        raise ValidationError(f"{row_id} needs USD and an HRC or CRC order.")
    delivery = iso_day(tr["delivery_date"], "Order delivery")
    tonnes = number(tr["order_tonnes"], "Order tonnes", places=3)
    if delivery.isoformat()[:7] != period or not tonnes:
        raise ValidationError(
            f"{row_id} needs positive tonnes and a delivery date in the reporting month."
        )
    defaults = scenario(
        dict(
            zip(
                SCENARIO_FIELDS,
                (
                    tr["order_price_usd_t"],
                    tr["order_cost_usd_t"],
                    tr["cash_discount_pct"],
                    tr["credit_days"],
                    tr["cash_floor_usd"],
                ),
                strict=True,
            )
        )
    )
    treasury = Treasury(
        row_id,
        period,
        number(tr["budget_fixed_usd"], "Budget fixed cost"),
        number(tr["actual_fixed_usd"], "Actual fixed cost"),
        number(tr["opening_cash_usd"], "Opening cash"),
        number(tr["opening_ar_usd"], "Opening receivables"),
        order_id,
        tr["order_product"],
        delivery,
        tonnes,
        defaults,
    )
    operations = []
    combinations = set()
    for row in rows(sources["operations"], "operations"):
        tag = claim(row["row_id"], "Operations row")
        pair = row["basis"], row["product"]
        if (
            row["period"] != period
            or pair[0] not in ("Actual", "Budget")
            or pair[1] not in PRODUCTS
            or pair in combinations
        ):
            raise ValidationError(
                f"{tag} needs a distinct Budget/Actual and HRC/CRC pair for {period}."
            )
        combinations.add(pair)
        operations.append(
            Operation(
                tag,
                *pair,
                number(row["tonnes"], f"{tag} tonnes", places=3),
                *[
                    number(row[key], f"{tag} {key}")
                    for key in (
                        "net_price_usd_t",
                        "material_usd_t",
                        "energy_usd_t",
                        "conversion_usd_t",
                    )
                ],
            )
        )
    if len(operations) != 4:
        raise ValidationError(
            "operations.csv needs one row per family for each of Budget and Actual."
        )
    ledger = []
    for row in rows(sources["ledger"], "ledger"):
        tag = claim(row["row_id"], "Ledger row")
        day = iso_day(row["date"], tag)
        if not treasury.start <= day <= treasury.end or row["category"] not in (
            *RECEIPTS,
            *PAYMENTS,
        ):
            raise ValidationError(
                f"{tag} needs a supported cash category and a date within {period}."
            )
        amount = number(row["amount_usd"], f"{tag} amount")
        if not amount:
            raise ValidationError(f"{tag} needs a positive cash posting.")
        ledger.append(CashEvent(tag, day, row["category"], amount))
    receipts = {
        category: total(e.amount for e in ledger if e.category == category)
        for category in RECEIPTS
    }
    revenue = total(row.revenue for row in operations if row.basis == "Actual")
    if receipts["prior_ar_collection"] > treasury.opening_ar:
        raise ValidationError(
            "Collections of opening receivables exceed the opening balance."
        )
    if receipts["cash_sales"] + receipts["current_ar_collection"] > revenue:
        raise ValidationError(
            "Cash sales plus current receivable collections exceed Actual revenue."
        )
    return Dataset(tuple(operations), treasury, tuple(ledger))


def read_sources(folder):
    result = {}
    for name in SHEETS:
        with (folder / f"{name}.csv").open("rb") as stream:
            result[name] = stream.read(MAX_CSV_BYTES + 1)
    return result


def display_json(value):
    return json.dumps(value, default=str, sort_keys=True, ensure_ascii=False)


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS datasets (
                    id TEXT PRIMARY KEY, operations BLOB NOT NULL,
                    treasury BLOB NOT NULL, ledger BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS decisions (
                    id INTEGER PRIMARY KEY,
                    dataset_id TEXT NOT NULL REFERENCES datasets(id),
                    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                    choice TEXT NOT NULL CHECK (choice IN ('cash', 'credit', 'defer')),
                    reviewer TEXT NOT NULL, reason TEXT NOT NULL, snapshot TEXT NOT NULL,
                    nonce TEXT NOT NULL UNIQUE
                );
                CREATE TABLE IF NOT EXISTS decision_retries (
                    nonce TEXT PRIMARY KEY NOT NULL,
                    decision_id INTEGER NOT NULL REFERENCES decisions(id)
                );
                CREATE INDEX IF NOT EXISTS decision_lookup
                    ON decisions(dataset_id, choice, reviewer, reason);
            """)

    def connect(self):
        db = sqlite3.connect(self.path, factory=ClosingConnection)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def import_sources(self, sources):
        load_dataset(sources)
        digest = hashlib.sha256()
        for name in SHEETS:
            digest.update(len(sources[name]).to_bytes(4, "big"))
            digest.update(sources[name])
        key = digest.hexdigest()
        with self.connect() as db:
            db.execute(
                "INSERT OR IGNORE INTO datasets VALUES (?, ?, ?, ?)",
                (key, *(sources[name] for name in SHEETS)),
            )
        return key

    def dataset_ids(self):
        with self.connect() as db:
            return [
                row[0]
                for row in db.execute("SELECT id FROM datasets ORDER BY rowid DESC")
            ]

    def sources(self, key):
        with self.connect() as db:
            row = db.execute(
                "SELECT operations, treasury, ledger FROM datasets WHERE id=?", (key,)
            ).fetchone()
        if row is None:
            raise ValidationError("Choose an imported dataset.")
        return dict(zip(SHEETS, row, strict=True))

    def record(self, key, assumptions, choice, reviewer, reason, nonce=None):
        entry, _ = self.record_with_status(key, assumptions, choice, reviewer, reason, nonce)
        return entry

    def record_with_status(self, key, assumptions, choice, reviewer, reason, nonce=None):
        if choice not in ("cash", "credit", "defer"):
            raise ValidationError("Choose a sales policy or defer the order.")
        reviewer, reason = reviewer.strip(), reason.strip()
        if not 1 <= len(reviewer) <= 64 or not 12 <= len(reason) <= 500:
            raise ValidationError(
                "Enter a reviewer (1–64 characters) and a reason (12–500 characters)."
            )
        result = assess(load_dataset(self.sources(key)), assumptions)
        selected = result.baseline if choice == "defer" else result.policies[choice]
        if choice != "defer" and (not selected.passes or selected.contribution <= 0):
            raise ValidationError(
                "This policy breaches the cash floor or has no positive contribution. Revise the terms or defer."
            )
        snapshot = display_json(
            {
                "model_version": MODEL_VERSION,
                "dataset_sha256": key,
                "assumptions": asdict(assumptions),
                "recommended": result.recommendation.key,
                "baseline": asdict(result.baseline),
                "options": {
                    name: asdict(value) for name, value in result.policies.items()
                },
                "selected": asdict(selected),
                "selected_minimum_cash": selected.trough.balance,
                "selected_floor_headroom": selected.headroom,
            }
        )
        nonce = nonce or uuid4().hex
        identity = (key, choice, reviewer, reason)
        normalized = normalized_assumptions(assumptions)

        def same_evaluation(saved):
            assessment = json.loads(saved)
            if assessment["model_version"] != MODEL_VERSION:
                return False
            terms = scenario({name: str(value) for name, value in assessment["assumptions"].items()})
            return normalized_assumptions(terms) == normalized

        with self.connect() as db:
            # Serialize matching and inserting, including submissions from different forms.
            db.execute("BEGIN IMMEDIATE")
            retry = db.execute(
                """SELECT id, dataset_id, choice, reviewer, reason, snapshot FROM decisions
                   WHERE nonce=? OR id=(SELECT decision_id FROM decision_retries WHERE nonce=?)""",
                (nonce, nonce),
            ).fetchone()
            if retry:
                entry, *recorded, saved = retry
                if tuple(recorded) != identity or not same_evaluation(saved):
                    raise ValidationError(
                        "This form was already submitted. Reopen the workbench to record another decision."
                    )
                return entry, True

            for entry, saved in db.execute(
                """SELECT id, snapshot FROM decisions
                   WHERE dataset_id=? AND choice=? AND reviewer=? AND reason=? ORDER BY id""",
                identity,
            ):
                if same_evaluation(saved):
                    db.execute("INSERT INTO decision_retries VALUES (?, ?)", (nonce, entry))
                    return entry, True

            entry = db.execute(
                """INSERT INTO decisions(dataset_id, choice, reviewer, reason, snapshot, nonce)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (*identity, snapshot, nonce),
            ).lastrowid
            return entry, False

    def decisions(self, key):
        with self.connect() as db:
            return db.execute(
                """SELECT id, created_at, choice, reviewer, reason FROM decisions
                               WHERE dataset_id=? ORDER BY id DESC LIMIT 10""",
                (key,),
            ).fetchall()

    def decision(self, key, decision_id):
        with self.connect() as db:
            row = db.execute(
                """SELECT created_at, choice, reviewer, reason, snapshot FROM decisions
                               WHERE dataset_id=? AND id=?""",
                (key, decision_id),
            ).fetchone()
        if row is None:
            raise ValidationError("Decision was not found for this dataset.")
        stamp, choice, reviewer, reason, snapshot = row
        return {
            "id": decision_id,
            "recorded_at": stamp,
            "choice": choice,
            "reviewer": reviewer,
            "reason": reason,
            "assessment": json.loads(snapshot),
        }


class ClosingConnection(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()
