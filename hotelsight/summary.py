"""One-glance summary of the reservations on the books, worked out from the saved predictions.

Everything here is an EXPECTED result: a reservation flagged as likely to cancel (probability 50% or more) counts as
an expected cancellation, the rest as expected stays. It is a planning view for the hotel manager, not a forecast.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import insights

HORIZONS = [("Next 7 days", 0, 7), ("8–30 days", 8, 30), ("31–90 days", 31, 90), ("Later", 91, 10 ** 6)]


def on_the_books(data: pd.DataFrame, today=None, as_given: bool = False) -> tuple[pd.DataFrame, str, bool]:
    """The saved reservations still to arrive, each counted once (the latest save wins).

    Returns (rows, label, upcoming). With no upcoming arrival, every saved reservation is summarised instead.
    With as_given, the rows were already chosen in a filter bar, so all of them are kept, past arrivals too."""
    today = pd.Timestamp(today if today is not None else pd.Timestamp.today()).normalize()
    d = insights.unique_reservations(data.dropna(subset=["arrival"]))                  # data is newest first
    if as_given:
        ahead = d["arrival"] >= today
        if not ahead.any():
            return d, "No upcoming arrivals in the filters, so every reservation in them is summarised", False
        return d, ("Reservations arriving from today" if ahead.all() else "Reservations in the filters"), True
    up = d[d["arrival"] >= today]
    if len(up):
        return up, "Reservations arriving from today", True
    return d, "No upcoming arrivals saved, so every saved reservation is summarised", False


def _records(rows: pd.DataFrame, h: pd.DataFrame) -> pd.DataFrame:
    recs = [json.loads(x or "{}") for x in h.loc[rows.index, "inputs_json"]]
    return pd.DataFrame(recs, index=rows.index)


def _riskiest(rows: pd.DataFrame, column: str) -> dict | None:
    """The group of one detail with the highest share likely to cancel, among groups big enough to matter."""
    b = insights.breakdown(rows, column)
    big = b[(b["bookings"] >= max(3, 0.05 * len(rows))) & (b["group"] != "Not given")]
    if big.empty:
        return None
    top = big.loc[big["share_flagged"].idxmax()]
    return {"group": str(top["group"]), "share": float(top["share_flagged"]), "flagged": int(top["flagged"]),
            "bookings": int(top["bookings"]), "revenue_flagged": float(top["revenue_flagged"])}


def _nights(rows: pd.DataFrame, expected_only: bool) -> pd.DataFrame:
    """Rooms occupied on each night by the reservations (only those expected to stay, when asked)."""
    s = rows[(rows["nights"] > 0) & ((rows["flagged"] == 0) if expected_only else True)]
    if s.empty:
        return pd.DataFrame(columns=["night", "rooms"])
    n = s["nights"].to_numpy().astype(int)
    nights = np.repeat(s["arrival"].to_numpy(), n) + np.concatenate([np.arange(k) for k in n]).astype("timedelta64[D]")
    return pd.Series(1, index=pd.DatetimeIndex(nights)).groupby(level=0).sum().rename("rooms").rename_axis(
        "night").reset_index()


def daily_outlook(rows: pd.DataFrame, today, days: int = 14) -> pd.DataFrame:
    """The hotel's day-by-day forecast: arrivals, likely cancellations, expected check-ins and check-outs, the rooms
    expected to be occupied each night with their room revenue and ADR, and the revenue at risk of that day's arrivals.
    Only the saved reservations arriving from today are counted, so guests who arrived before today are not in the
    check-outs, rooms or revenue."""
    today = pd.Timestamp(today).normalize()
    arrival = rows["arrival"].dt.normalize()
    nights = rows["nights"].fillna(0).clip(lower=0).astype(int)
    departure = arrival + pd.to_timedelta(nights, unit="D")
    stays = (rows["flagged"] == 0) & (nights > 0)
    rate = rows["adr"] if "adr" in rows else pd.Series(np.nan, index=rows.index)
    rate = rate.fillna(rows["stay_value"] / nights.where(nights > 0)).fillna(0)        # room rate per night
    out = []
    for day in pd.date_range(today, periods=days, freq="D"):
        arriving = arrival == day
        in_house = stays & (arrival <= day) & (departure > day)
        rooms, revenue = int(in_house.sum()), float(rate[in_house].sum())
        out.append({"Date": day, "Arrivals": int(arriving.sum()),
                    "Likely to cancel": int((arriving & (rows["flagged"] == 1)).sum()),
                    "Expected check-ins": int((arriving & (rows["flagged"] == 0)).sum()),
                    "Expected check-outs": int((stays & (departure == day)).sum()),
                    "Rooms occupied (expected)": rooms, "Room revenue (EUR)": revenue,
                    "ADR (EUR)": revenue / rooms if rooms else float("nan"),
                    "Revenue at risk (EUR)": float(rows.loc[arriving & (rows["flagged"] == 1), "stay_value"].sum())})
    return pd.DataFrame(out)


def booking_summary(data: pd.DataFrame, h: pd.DataFrame, history: pd.DataFrame | None = None,
                    follow_ups: pd.DataFrame | None = None, today=None, as_given: bool = False) -> dict | None:
    """Everything the Overview's booking summary and the summary report show, in one dictionary. With as_given,
    data is the selection of a filter bar and every row in it is summarised (see on_the_books)."""
    today = pd.Timestamp(today if today is not None else pd.Timestamp.today()).normalize()
    every, label, upcoming = on_the_books(data, today, as_given)
    # a guest who said they will cancel is off the books, but still counts as followed up below
    rows = every[~every["released"]] if "released" in every else every
    if rows.empty:
        return None
    s = insights.summary(rows)
    nights = float(rows["nights"].sum())
    nights_risk = float(s["nights_flagged"])
    expected_revenue = s["revenue"] - s["revenue_flagged"]
    rec = _records(rows, h)
    guests = int(sum(rec.get(c, pd.Series(0, index=rec.index)).fillna(0).sum()
                     for c in ("adults", "children", "babies")))
    out = {
        "label": label, "upcoming": upcoming, "today": today,
        "first": rows["arrival"].min(), "last": rows["arrival"].max(),
        "reservations": int(s["bookings"]), "guests": guests,
        "flagged": int(s["flagged"]), "share_flagged": float(s["share_flagged"]),
        "expected_arrivals": int(s["expected_arrivals"]),
        "revenue": float(s["revenue"]), "revenue_flagged": float(s["revenue_flagged"]),
        "expected_revenue": float(expected_revenue),
        "share_revenue_flagged": float(s["revenue_flagged"] / s["revenue"]) if s["revenue"] else 0.0,
        "nights": nights, "nights_flagged": nights_risk, "nights_expected": nights - nights_risk,
        "expected_adr": float(expected_revenue / (nights - nights_risk)) if nights - nights_risk else float("nan"),
        "bands": insights.bands(rows),
    }

    # the usual cancellation rate for the same arrival months, from the booking history
    out["history_rate"] = None
    if history is not None and len(history):
        rates = history.groupby(history["arrival"].dt.month)["cancelled"].mean()
        months = rows["arrival"].dt.month.value_counts()
        known = months[months.index.isin(rates.index)]
        if len(known):
            out["history_rate"] = float((known * rates.reindex(known.index)).sum() / known.sum())

    # when: arrivals by how soon they come
    days = (rows["arrival"] - today).dt.days
    horizon = []
    for name, lo, hi in HORIZONS if upcoming else []:
        r = rows[(days >= lo) & (days <= hi)]
        if len(r):
            t = insights.summary(r)
            horizon.append({"When": name, "Arrivals": t["bookings"], "Likely to cancel": t["flagged"],
                            "Likely to cancel %": t["share_flagged"] * 100,
                            "Revenue at risk (EUR)": t["revenue_flagged"],
                            "Expected revenue (EUR)": t["revenue"] - t["revenue_flagged"]})
    out["horizons"] = pd.DataFrame(horizon)

    out["next_days"] = daily_outlook(rows[rows["arrival"] >= today], today) if upcoming else pd.DataFrame()
    out["properties_count"] = int(rows["hotel"].nunique())
    w = insights.weekly(rows)
    out["weekly"] = w
    out["busiest_week"] = w.loc[w["expected_arrivals"].idxmax()] if len(w) else None
    out["riskiest_week"] = w.loc[w["flagged"].idxmax()] if len(w) and w["flagged"].max() > 0 else None
    occ = _nights(rows, expected_only=True)
    out["busiest_night"] = occ.loc[occ["rooms"].idxmax()] if len(occ) else None

    # where: by property, and the riskiest groups
    props = []
    for hotel, r in rows.groupby("hotel"):
        t = insights.summary(r)
        props.append({"Property": hotel, "Arrivals": t["bookings"], "Likely to cancel": t["flagged"],
                      "Likely to cancel %": t["share_flagged"] * 100, "Revenue at risk (EUR)": t["revenue_flagged"],
                      "Expected revenue (EUR)": t["revenue"] - t["revenue_flagged"]})
    out["properties"] = pd.DataFrame(props)
    out["riskiest"] = {name: _riskiest(rows, col) for name, col in
                       [("Booking source", "market_segment"), ("Booking window", "lead_band"),
                        ("Deposit", "deposit_type"), ("Guest country", "country")]}
    out["reasons"] = insights.reasons(rows, top=3)

    # who to contact, and how far the team has got: the same queue as Guest follow-up
    todo = insights.with_follow_ups(insights.schedule(insights.contact_list(every), today), follow_ups)
    todo = insights.queue(todo, today) if len(todo) else todo.assign(queue=pd.Series(dtype=str), due=pd.NaT)
    todo["done"] = todo["queue"] == "Done"
    open_ = todo[~todo["done"]]
    out["contact"] = open_
    out["to_contact"] = int(len(open_))
    out["overdue"] = int((open_["queue"] == "Overdue").sum())
    out["due_today"] = int((open_["queue"] == "Today").sum())
    out["contact_today"] = out["overdue"] + out["due_today"]          # due now: overdue or due today
    out["followed_up"] = int(todo["done"].sum())
    out["flagged_total"] = int(len(todo))
    out["applied"] = applied_results(every)
    return out


def applied_results(rows: pd.DataFrame) -> dict:
    """How many recorded follow-up results the booking numbers already include, by result."""
    s = rows["follow_up"] if "follow_up" in rows else pd.Series("", index=rows.index)
    return {"confirmed": int((s == "Confirmed, will arrive").sum()), "changed": int((s == "Changed the booking").sum()),
            "cancelled": int((s == "Guest will cancel").sum())}


def applied_note(a: dict) -> str:
    """One plain sentence on the follow-up results included in the numbers, or '' when there are none."""
    parts = [f"{n} {what}" for n, what in [(a["confirmed"], "confirmed"), (a["changed"], "changed to new dates"),
                                          (a["cancelled"], "cancelled and taken off the books")] if n]
    if not parts:
        return ""
    return ("Includes the results recorded in Guest follow-up: " + ", ".join(parts[:-1])
            + (" and " if len(parts) > 1 else "") + parts[-1] + ". Confirmed and changed bookings are no longer "
            "counted as likely to cancel.")


# ------------------------------------------------------------------ downloads
def _euro(x) -> str:
    return "—" if x is None or x != x else f"€{x:,.0f}"


def attention_points(s: dict, money=_euro) -> list[str]:
    """The few things a manager should act on first, as short plain sentences (most urgent first)."""
    pts = []
    if s["contact_today"]:
        pts.append(f"Reconfirm {insights.plural(s['contact_today'], 'guest')} now, {s['overdue']:,} overdue and "
                   f"{s['due_today']:,} due today.")
    hz = s["horizons"]
    if len(hz) and hz.iloc[0]["When"] == "Next 7 days":
        r = hz.iloc[0]
        pts.append(f"Next 7 days, {insights.plural(r['Arrivals'], 'arrival')}, {int(r['Likely to cancel']):,} likely "
                   f"to cancel with {money(r['Revenue at risk (EUR)'])} at risk.")
    if s["history_rate"] is not None:
        diff = (s["share_flagged"] - s["history_rate"]) * 100
        side = "above" if diff > 0 else "below"
        pts.append(f"{s['share_flagged']:.1%} of reservations are likely to cancel, {abs(diff):.1f} pts {side} the "
                   f"usual {s['history_rate']:.1%} for these months." if abs(diff) >= 0.05 else
                   f"{s['share_flagged']:.1%} of reservations are likely to cancel, the same as usual for these months.")
    if s["riskiest_week"] is not None:
        r = s["riskiest_week"]
        pts.append(f"Riskiest week starts {r['week']:%a %d %b %Y}, {int(r['flagged'])} of "
                   f"{int(r['bookings'])} arrivals likely to cancel.")
    if s["busiest_night"] is not None:
        n = s["busiest_night"]
        pts.append(f"Busiest night is {n['night']:%a %d %b %Y}, with {int(n['rooms'])} rooms expected to be occupied.")
    return pts


def contact_order(s: dict) -> pd.DataFrame:
    """Guests still to contact, most urgent first: overdue, due today, this week, later, then by risk."""
    c = s["contact"]
    if c.empty:
        return c
    rank = {q: i for i, q in enumerate(insights.QUEUES)}
    return (c.assign(_q=c["queue"].map(rank).fillna(len(rank)))
            .sort_values(["_q", "due", "probability"], ascending=[True, True, False], na_position="last")
            .drop(columns="_q"))


def excel_report(s: dict, to_excel=None, code: str = "EUR", fx: dict | None = None) -> bytes:
    """The summary as a formatted Excel workbook (see summary_export), with amounts in the currency code.
    to_excel is kept for old callers."""
    from .summary_export import excel_report as build
    return build(s, code=code, fx=fx)
