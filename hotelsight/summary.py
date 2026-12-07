"""One-glance summary of the reservations on the books, worked out from the saved predictions.

Everything here is an EXPECTED result: a reservation flagged as likely to cancel (probability 50% or more) counts as
an expected cancellation, the rest as expected stays. It is a planning view for the hotel manager, not a forecast.
"""
from __future__ import annotations

import io
import json

import numpy as np
import pandas as pd

from . import insights

HORIZONS = [("Next 7 days", 0, 7), ("8–30 days", 8, 30), ("31–90 days", 31, 90), ("Later", 91, 10 ** 6)]


def on_the_books(data: pd.DataFrame, today=None) -> tuple[pd.DataFrame, str, bool]:
    """The saved reservations still to arrive, each counted once (the latest save wins).

    Returns (rows, label, upcoming). With no upcoming arrival, every saved reservation is summarised instead."""
    today = pd.Timestamp(today if today is not None else pd.Timestamp.today()).normalize()
    d = insights.unique_reservations(data.dropna(subset=["arrival"]))                  # data is newest first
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


def booking_summary(data: pd.DataFrame, h: pd.DataFrame, history: pd.DataFrame | None = None,
                    follow_ups: pd.DataFrame | None = None, today=None) -> dict | None:
    """Everything the Overview's booking summary and the summary report show, in one dictionary."""
    today = pd.Timestamp(today if today is not None else pd.Timestamp.today()).normalize()
    rows, label, upcoming = on_the_books(data, today)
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

    # who to contact, and how far the team has got: the same queue as the Action list
    todo = insights.with_follow_ups(insights.schedule(insights.contact_list(rows), today), follow_ups)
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
    return out


# ------------------------------------------------------------------ downloads
def _euro(x) -> str:
    return "—" if x is None or x != x else f"€{x:,.0f}"


def summary_lines(s: dict, money=_euro) -> list[tuple[str, str, str]]:
    """(section, measure, value) rows: the summary as a plain table, used by the Excel and PDF reports."""
    hist = (f"{(s['share_flagged'] - s['history_rate']) * 100:+.1f} pts vs the usual "
            f"{s['history_rate']:.1%} for these months" if s["history_rate"] is not None else "")
    lines = [
        ("On the books", "Reservations", f"{s['reservations']:,}"),
        ("On the books", "Arrival dates", f"{s['first']:%d %b %Y} – {s['last']:%d %b %Y}"),
        ("On the books", "Guests", f"{s['guests']:,}"),
        ("On the books", "Room nights booked", f"{s['nights']:,.0f}"),
        ("Money", "Booked room revenue", money(s["revenue"])),
        ("Money", "Revenue at risk", f"{money(s['revenue_flagged'])} ({s['share_revenue_flagged']:.0%} of booked)"),
        ("Money", "Expected room revenue", money(s["expected_revenue"])),
        ("Money", "Expected average daily rate", money(s["expected_adr"])),
        ("Risk", "Likely to cancel", f"{s['flagged']:,} of {s['reservations']:,} ({s['share_flagged']:.1%})"),
        ("Risk", "Compared with history", hist or "—"),
        ("Risk", "Expected arrivals", f"{s['expected_arrivals']:,}"),
        ("Rooms", "Room nights expected to stay", f"{s['nights_expected']:,.0f} of {s['nights']:,.0f}"),
    ]
    if s["busiest_week"] is not None:
        b = s["busiest_week"]
        lines.append(("Rooms", "Busiest week", f"Week of {b['week']:%d %b %Y}: {int(b['expected_arrivals'])} "
                                              "expected arrivals"))
    if s["busiest_night"] is not None:
        n = s["busiest_night"]
        lines.append(("Rooms", "Busiest night", f"{n['night']:%a %d %b %Y}: {int(n['rooms'])} rooms expected"))
    if s["riskiest_week"] is not None:
        r = s["riskiest_week"]
        lines.append(("Risk", "Riskiest week", f"Week of {r['week']:%d %b %Y}: {int(r['flagged'])} of "
                                              f"{int(r['bookings'])} likely to cancel"))
    for name, g in s["riskiest"].items():
        if g:
            lines.append(("Where the risk is", f"Riskiest {name.lower()}",
                          f"{g['group']}: {g['share']:.0%} likely to cancel ({g['flagged']} of {g['bookings']})"))
    for _, r in s["reasons"].iterrows():
        lines.append(("What to do", f"{r['reason']} ({int(r['bookings'])})", r["action"]))
    lines += [("Action list", "Guests still to contact", f"{s['to_contact']:,}"),
              ("Action list", "Due now", f"{s['contact_today']:,} ({s['overdue']:,} overdue, {s['due_today']:,} due today)"),
              ("Action list", "Followed up", f"{s['followed_up']:,} of {s['flagged_total']:,}")]
    return lines


def contact_table(s: dict, n: int | None = None) -> pd.DataFrame:
    c = s["contact"] if n is None else s["contact"].head(n)
    return pd.DataFrame({"Priority": c["priority"], "Contact by": c["contact_by"].dt.strftime("%d %b %Y"),
                         "Arrival": c["arrival"].dt.strftime("%d %b %Y"), "Reference": c["reference"],
                         "Guest": c.get("guest_name", ""), "Risk": (c["probability"] * 100).round(0).astype(int),
                         "Main reason": c["reason"], "Suggested action": c["action"],
                         "Stay value (EUR)": c["stay_value"].round(2), "Property": c["hotel"]})


def excel_report(s: dict, to_excel) -> bytes:
    """The summary as an Excel workbook: the summary, when, where, and the guests to contact."""
    sheets = {"Summary": pd.DataFrame(summary_lines(s), columns=["Section", "Measure", "Value"])}
    if len(s["horizons"]):
        sheets["When they arrive"] = s["horizons"].round(2)
    sheets["By property"] = s["properties"].round(2)
    w = s["weekly"]
    if len(w):
        sheets["By week"] = pd.DataFrame({"Week of": w["week"].dt.strftime("%Y-%m-%d"), "Arrivals": w["bookings"],
                                          "Likely to cancel": w["flagged"],
                                          "Expected arrivals": w["expected_arrivals"],
                                          "Revenue at risk (EUR)": w["revenue_flagged"].round(2)})
    sheets["Guests to contact"] = contact_table(s)
    return to_excel(sheets)


def pdf_report(s: dict, money=_euro, generated=None) -> bytes:
    """A one-page A4 summary for a morning meeting or the owner (drawn with matplotlib, no extra package)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    ink, muted, blue, red, line = "#0F1B2D", "#55637A", "#1D4ED8", "#B42D33", "#CBD5E1"
    fig = plt.figure(figsize=(8.27, 11.69))
    fig.patch.set_facecolor("white")
    y = [0.955]

    def text(x, s_, size=9, color=ink, weight="normal", dy=0.0, **kw):
        fig.text(x, y[0], s_, fontsize=size, color=color, fontweight=weight, va="top", family="DejaVu Sans", **kw)
        y[0] -= dy

    def rule():
        fig.add_artist(plt.Line2D([0.06, 0.94], [y[0], y[0]], color=line, lw=0.8))
        y[0] -= 0.012

    text(0.06, "HotelSight  ·  Booking summary", 17, blue, "bold", 0.03)
    text(0.06, f"{s['label']}: {s['reservations']:,} reservations arriving {s['first']:%d %b %Y} – "
               f"{s['last']:%d %b %Y}", 9.5, muted, dy=0.017)
    text(0.06, f"Generated {generated or pd.Timestamp.now():%d %b %Y, %H:%M}. Expected results from the model's "
               "predictions: a reservation at 50% or more counts as likely to cancel.", 8, muted, dy=0.022)
    rule()

    tiles = [("Booked room revenue", money(s["revenue"]), f"{s['nights']:,.0f} room nights", ink),
             ("Revenue at risk", money(s["revenue_flagged"]), f"{s['share_revenue_flagged']:.0%} of booked", red),
             ("Expected room revenue", money(s["expected_revenue"]), f"ADR {money(s['expected_adr'])}", ink),
             ("Likely to cancel", f"{s['share_flagged']:.1%}", f"{s['flagged']:,} of {s['reservations']:,}", red)]
    for i, (k, v, sub, col) in enumerate(tiles):
        x = 0.06 + i * 0.225
        fig.text(x, y[0], k, fontsize=8, color=muted, va="top")
        fig.text(x, y[0] - 0.018, v, fontsize=15, color=col, fontweight="bold", va="top")
        fig.text(x, y[0] - 0.045, sub, fontsize=7.5, color=muted, va="top")
    y[0] -= 0.07
    rule()

    def table(title, df, cols, widths, money_cols=(), pct_cols=(), heads=None):
        text(0.06, title, 11, blue, "bold", 0.022)
        if df is None or df.empty:
            text(0.06, "Nothing to show.", 8.5, muted, dy=0.02); return
        xs = np.cumsum([0.06] + widths[:-1])
        for x, c in zip(xs, heads or cols):
            fig.text(x, y[0], c, fontsize=8, color=muted, fontweight="bold", va="top")
        y[0] -= 0.017
        for _, r in df.iterrows():
            for x, c in zip(xs, cols):
                v = r[c]
                v = money(v) if c in money_cols else (f"{v:.0f}%" if c in pct_cols else
                                                      (f"{v:,}" if isinstance(v, (int, np.integer)) else str(v)))
                fig.text(x, y[0], v[:60], fontsize=8.5, color=ink, va="top")
            y[0] -= 0.016
        y[0] -= 0.008

    HEADS = ["When", "Arrivals", "Likely to cancel", "Share", "Revenue at risk", "Expected revenue"]
    hz = s["horizons"]
    table("When do they arrive?", hz, ["When", "Arrivals", "Likely to cancel", "Likely to cancel %",
                                       "Revenue at risk (EUR)", "Expected revenue (EUR)"],
          [0.16, 0.11, 0.15, 0.12, 0.17, 0.17], money_cols=("Revenue at risk (EUR)", "Expected revenue (EUR)"),
          pct_cols=("Likely to cancel %",), heads=HEADS)
    table("By property", s["properties"], ["Property", "Arrivals", "Likely to cancel", "Likely to cancel %",
                                           "Revenue at risk (EUR)", "Expected revenue (EUR)"],
          [0.16, 0.11, 0.15, 0.12, 0.17, 0.17], money_cols=("Revenue at risk (EUR)", "Expected revenue (EUR)"),
          pct_cols=("Likely to cancel %",), heads=["Property"] + HEADS[1:])
    rule()

    text(0.06, "Key points", 11, blue, "bold", 0.022)
    for sec, k, v in summary_lines(s, money):
        if sec in ("Rooms", "Where the risk is") or k in ("Compared with history", "Riskiest week"):
            if v and v != "—":
                text(0.07, f"•  {k}: {v}"[:120], 8.5, dy=0.017)
    y[0] -= 0.006
    text(0.06, "What to do", 11, blue, "bold", 0.022)
    for _, r in s["reasons"].iterrows():
        text(0.07, f"•  {r['reason']} ({int(r['bookings'])} reservations)"[:110], 8.5, ink, "bold", 0.015)
        text(0.09, r["action"][:120], 8.2, muted, dy=0.017)
    text(0.07, f"•  Action list: {s['to_contact']:,} guests still to contact, {s['contact_today']:,} due now, "
               f"{s['followed_up']:,} of {s['flagged_total']:,} followed up.", 8.5, dy=0.02)
    rule()

    top = contact_table(s, 12)
    text(0.06, "Contact first", 11, blue, "bold", 0.022)
    cols, widths = ["Contact by", "Arrival", "Reference", "Risk", "Main reason"], [0.13, 0.13, 0.17, 0.07, 0.4]
    xs = np.cumsum([0.06] + widths[:-1])
    for x, c in zip(xs, cols):
        fig.text(x, y[0], c, fontsize=8, color=muted, fontweight="bold", va="top")
    y[0] -= 0.016
    for _, r in top.iterrows():
        if y[0] < 0.05:
            break
        for x, c in zip(xs, cols):
            v = f"{r[c]}%" if c == "Risk" else str(r[c] if r[c] is not None else "")
            fig.text(x, y[0], v[:58], fontsize=8, color=red if c == "Risk" else ink, va="top")
        y[0] -= 0.0145
    fig.text(0.5, 0.025, "HotelSight · expected results are a planning guide, not a forecast · reasons are patterns "
                         "from past bookings, not proven causes", fontsize=6.8, color=muted, ha="center")
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        pdf.savefig(fig)
    plt.close(fig)
    return buf.getvalue()
