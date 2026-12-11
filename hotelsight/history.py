"""Saved prediction history: a small SQLite file next to the package (one row per scored booking).

The location can be changed with the HOTELSIGHT_HISTORY_DB environment variable (the tests use a
temporary file). Nothing here touches the frozen experiment.
"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

import pandas as pd

from .paths import ROOT

COLUMNS = ["id", "created_at", "source", "batch_id", "batch_name", "reference", "hotel", "arrival",
           "probability", "predicted_cancel", "threshold", "top_raising", "top_lowering", "actual_cancelled",
           "inputs_json", "model_sha256", "contact_json"]
FOLLOW_UP_STATUSES = ["To contact", "No answer, try again", "Confirmed, will arrive", "Changed the booking",
                      "Guest will cancel"]
OPEN_STATUSES = FOLLOW_UP_STATUSES[:2]                 # still needs someone to act
FOLLOW_UP_EXTRA = ["retry_on", "handled_by", "details_json"]
# Past bookings with known outcomes, scored only to check the model against what really happened. They stay in the
# prediction history but are not current bookings, so the risk, action and summary views leave them out.
MODEL_CHECK = "model_check"
MODEL_CHECK_NAME = "Model check – 200 past bookings with real outcomes"


def is_model_check(h: pd.DataFrame) -> pd.Series:
    """True for rows saved as a model check (older saves of the sample are recognised by their name)."""
    return (h["source"] == MODEL_CHECK) | h["batch_name"].fillna("").str.startswith(("Sample – ", "Model check – "))


def db_path() -> Path:
    return Path(os.environ.get("HOTELSIGHT_HISTORY_DB") or ROOT / "history" / "predictions.db")


def _connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("""CREATE TABLE IF NOT EXISTS predictions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, source TEXT NOT NULL,
        batch_id TEXT NOT NULL, batch_name TEXT, reference TEXT, hotel TEXT, arrival TEXT,
        probability REAL NOT NULL, predicted_cancel INTEGER NOT NULL, threshold REAL NOT NULL,
        top_raising TEXT, top_lowering TEXT, actual_cancelled INTEGER, inputs_json TEXT, model_sha256 TEXT,
        contact_json TEXT)""")
    if "contact_json" not in {r[1] for r in con.execute("PRAGMA table_info(predictions)")}:   # older files
        con.execute("ALTER TABLE predictions ADD COLUMN contact_json TEXT")
    con.execute("""CREATE TABLE IF NOT EXISTS follow_ups (
        reference TEXT NOT NULL, arrival TEXT NOT NULL, status TEXT NOT NULL, note TEXT, updated_at TEXT NOT NULL,
        retry_on TEXT, handled_by TEXT, details_json TEXT, PRIMARY KEY (reference, arrival))""")
    have = {r[1] for r in con.execute("PRAGMA table_info(follow_ups)")}
    for col in FOLLOW_UP_EXTRA:                                  # older files: add the newer columns
        if col not in have:
            con.execute(f"ALTER TABLE follow_ups ADD COLUMN {col} TEXT")
    con.execute("""CREATE TABLE IF NOT EXISTS follow_up_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, reference TEXT NOT NULL, arrival TEXT NOT NULL, status TEXT NOT NULL,
        note TEXT, retry_on TEXT, handled_by TEXT, details_json TEXT, created_at TEXT NOT NULL)""")
    return con


def new_batch_id() -> str:
    return uuid.uuid4().hex[:12]


def save(entries: list, source: str, batch_name: str, threshold: float, model_sha256: str,
         batch_id: str | None = None) -> str:
    """entries: dicts with reference, hotel, arrival, probability, top_raising, top_lowering, record, actual and
    an optional contact dict (guest name, phone, email)."""
    batch_id = batch_id or new_batch_id()
    now = datetime.now().isoformat(timespec="seconds")
    rows = [(now, source, batch_id, batch_name, e.get("reference"), e.get("hotel"), e.get("arrival"),
             float(e["probability"]), int(e["probability"] >= threshold), threshold, e.get("top_raising"),
             e.get("top_lowering"), e.get("actual"), json.dumps(e.get("record"), default=float), model_sha256,
             json.dumps(e["contact"]) if e.get("contact") else None)
            for e in entries]
    with _connect() as con:
        con.executemany(f"INSERT INTO predictions ({', '.join(COLUMNS[1:])}) VALUES ({', '.join('?' * (len(COLUMNS) - 1))})",
                        rows)
    return batch_id


def load() -> pd.DataFrame:
    with _connect() as con:
        df = pd.read_sql_query("SELECT * FROM predictions ORDER BY id DESC", con)
    df["created_at"] = pd.to_datetime(df["created_at"])
    return df


def with_stay(df: pd.DataFrame) -> pd.DataFrame:
    """Add each saved reservation's nights and stay value (room rate x nights, EUR) from its stored inputs."""
    recs = [json.loads(x or "{}") for x in df["inputs_json"]]
    nights = [(r.get("stays_in_weekend_nights") or 0) + (r.get("stays_in_week_nights") or 0) for r in recs]
    value = [r["adr"] * n if r.get("adr") is not None else None for r, n in zip(recs, nights)]
    return df.assign(nights=nights, stay_value=pd.to_numeric(pd.Series(value, index=df.index, dtype="object")))


def delete_batch(batch_id: str) -> int:
    with _connect() as con:
        return con.execute("DELETE FROM predictions WHERE batch_id = ?", (batch_id,)).rowcount


def delete_ids(ids) -> int:
    """Delete individual saved predictions by their row id."""
    ids = [int(i) for i in ids]
    if not ids:
        return 0
    with _connect() as con:
        return con.execute(f"DELETE FROM predictions WHERE id IN ({','.join('?' * len(ids))})", ids).rowcount


def clear() -> int:
    with _connect() as con:
        con.execute("DELETE FROM follow_ups")
        con.execute("DELETE FROM follow_up_log")
        return con.execute("DELETE FROM predictions").rowcount


def set_follow_up(reference: str, arrival: str, status: str, note: str = "", retry_on=None, handled_by: str = "",
                  details: dict | None = None) -> None:
    """Record what the reservations team did about one flagged booking. The current state keeps one row per booking
    (last update wins) and every update is also added to the contact log, so earlier attempts are not lost.

    retry_on: the date to try again (for "No answer, try again"). details: what the result needs, for example
    whether a deposit was taken or the new dates of a changed booking."""
    if status not in FOLLOW_UP_STATUSES:
        raise ValueError(f"Unknown status: {status}")
    retry = pd.Timestamp(retry_on).strftime("%Y-%m-%d") if retry_on is not None and status == FOLLOW_UP_STATUSES[1]         else None
    row = (str(reference), str(arrival), status, (note or "").strip(), datetime.now().isoformat(timespec="seconds"),
           retry, (handled_by or "").strip(), json.dumps(details or {}, default=str))
    with _connect() as con:
        con.execute("INSERT OR REPLACE INTO follow_ups (reference, arrival, status, note, updated_at, retry_on, "
                    "handled_by, details_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", row)
        con.execute("INSERT INTO follow_up_log (reference, arrival, status, note, created_at, retry_on, handled_by, "
                    "details_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", row)


def follow_ups() -> pd.DataFrame:
    """The latest result of each followed-up booking, with the number of contact attempts recorded for it."""
    with _connect() as con:
        df = pd.read_sql_query(
            "SELECT f.*, (SELECT COUNT(*) FROM follow_up_log l WHERE l.reference = f.reference AND l.arrival = f.arrival "
            "AND l.status != 'To contact') AS attempts FROM follow_ups f", con)
    df["updated_at"] = pd.to_datetime(df["updated_at"])
    df["retry_on"] = pd.to_datetime(df["retry_on"])
    df["handled_by"] = df["handled_by"].fillna("")
    # results recorded before the contact log existed count as one attempt
    df["attempts"] = df["attempts"].where((df["attempts"] > 0) | (df["status"] == "To contact"), 1)
    df["details"] = [json.loads(x) if x else {} for x in df["details_json"]]
    return df.drop(columns="details_json")


def contact_log(reference: str, arrival: str) -> pd.DataFrame:
    """Every recorded attempt for one booking, newest first."""
    with _connect() as con:
        df = pd.read_sql_query("SELECT * FROM follow_up_log WHERE reference = ? AND arrival = ? ORDER BY id DESC", con,
                               params=(str(reference), str(arrival)))
    df["created_at"] = pd.to_datetime(df["created_at"])
    df["retry_on"] = pd.to_datetime(df["retry_on"])
    df["details"] = [json.loads(x) if x else {} for x in df["details_json"]]
    return df.drop(columns="details_json")
