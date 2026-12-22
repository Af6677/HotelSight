"""Hotel insights built from saved predictions.

Weekly figures, where the risk comes from, risk bands, the most common reasons and a suggested action for each.
Pure pandas on the prediction history: the model is not called and nothing is refitted.
Probabilities come from a class-weighted model, so counts of flagged reservations are used, never sums of
probabilities as an "expected number of cancellations".
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .contract import display_value

LEAD_BINS = [-1, 7, 30, 90, 180, 365, np.inf]
LEAD_LABELS = ["0–7 days", "8–30 days", "31–90 days", "91–180 days", "181–365 days", "Over 365 days"]
STAY_BINS = [-1, 1, 2, 3, 5, 7, np.inf]
STAY_LABELS = ["1 night", "2 nights", "3 nights", "4–5 nights", "6–7 nights", "8+ nights"]
BAND_EDGES = [0, .30, .50, .70, 1.000001]
BAND_LABELS = ["Low (below 30%)", "Watch (30–50%)", "High (50–70%)", "Very high (70% and above)"]

BREAKDOWNS = {                      # label shown to the manager -> column in prepare()
    "Lead time": "lead_band",
    "Deposit type": "deposit_type",
    "Booking source": "market_segment",
    "Customer type": "customer_type",
    "Guest country (top 10)": "country",
    "Returning or first-time guest": "guest",
    "Length of stay": "stay_band",
    "Property": "hotel",
}

# Main factor (the friendly name before ':' in top_raising) -> what a hotel can do about it.
# Deposit, source and customer type depend on the value, so they are matched on the full text first.
ACTIONS_BY_TEXT = {
    "Deposit type: No deposit": "Ask for a deposit or a card guarantee, or offer a prepaid rate.",
    "Deposit type: Non-refundable": "Reconfirm with the agent or group organiser. In this data most "
                                    "non-refundable bookings were still cancelled.",
    "Booking source (market segment): Online travel agent": "Contact the guest directly to reconfirm, and invite "
                                                            "them to book direct next time.",
    "Booking source (market segment): Groups": "Check the group's release date and rooming list with the organiser.",
    "Booking source (market segment): Offline agent": "Check the allotment release date with the agent or tour "
                                                     "operator.",
}
ACTIONS_BY_FACTOR = {
    "Lead time (days before arrival)": "Send a reconfirmation about 30 days before arrival.",
    "Guest country": "Send a reconfirmation in the guest's language before arrival.",
    "Special requests": "Contact the guest to personalise the stay, for example room or bed preference.",
    "Car parking spaces": "Mention parking or transfer options in the reconfirmation.",
    "Previous cancellations": "Ask for a deposit or card guarantee for this guest.",
    "Customer type": "Check the contract or group terms for this booking.",
    "Average daily rate (EUR)": "Offer a choice between a flexible rate and a prepaid rate.",
    "Booking source (market segment)": "Reconfirm the booking with the guest or the booking channel.",
    "Deposit type": "Ask for a deposit or a card guarantee.",
}
DEFAULT_ACTION = "Reconfirm the booking with the guest before arrival."


def suggested_action(reason: str) -> str:
    """Suggested hotel action for a 'Factor: value' reason text."""
    if not isinstance(reason, str) or not reason.strip():
        return DEFAULT_ACTION
    for text, action in ACTIONS_BY_TEXT.items():
        if reason.startswith(text):
            return action
    return ACTIONS_BY_FACTOR.get(reason.split(":")[0].strip(), DEFAULT_ACTION)


def risk_band(probability) -> pd.Categorical:
    return pd.cut(pd.Series(probability, dtype=float), BAND_EDGES, labels=BAND_LABELS, right=False)


def prepare(h: pd.DataFrame, countries: dict | None = None) -> pd.DataFrame:
    """history.with_stay() output -> one tidy row per saved prediction for the insight views."""
    recs = pd.DataFrame([json.loads(x or "{}") for x in h["inputs_json"]], index=h.index)
    col = lambda name: recs[name] if name in recs else pd.Series(np.nan, index=h.index)   # noqa: E731
    out = pd.DataFrame(index=h.index)
    out["reference"] = h["reference"] if "reference" in h else None
    out["arrival"] = pd.to_datetime(h["arrival"], errors="coerce", format="%Y-%m-%d")
    out["week"] = out["arrival"] - pd.to_timedelta(out["arrival"].dt.weekday, unit="D")   # Monday of arrival week
    out["probability"] = h["probability"].astype(float)
    out["flagged"] = h["predicted_cancel"].astype(int)
    # after history.apply_follow_ups: the model's own flag, the recorded result and the original follow-up key
    out["model_flagged"] = (h["model_predicted_cancel"] if "model_predicted_cancel" in h else h["predicted_cancel"]).astype(int)
    out["follow_up"] = h["follow_up"] if "follow_up" in h else ""
    out["released"] = h["released"].astype(bool) if "released" in h else False
    if "follow_up_ref" in h:
        out["follow_up_ref"], out["follow_up_arrival"] = h["follow_up_ref"], h["follow_up_arrival"]
    out["actual"] = pd.to_numeric(h["actual_cancelled"], errors="coerce")
    out["nights"] = pd.to_numeric(h["nights"], errors="coerce")
    out["stay_value"] = pd.to_numeric(h["stay_value"], errors="coerce")
    out["adr"] = pd.to_numeric(col("adr"), errors="coerce")
    out["lead_time"] = pd.to_numeric(col("lead_time"), errors="coerce")
    out["lead_band"] = pd.cut(out["lead_time"], LEAD_BINS, labels=LEAD_LABELS)
    out["stay_band"] = pd.cut(out["nights"], STAY_BINS, labels=STAY_LABELS)
    out["guest"] = np.where(pd.to_numeric(col("is_repeated_guest"), errors="coerce") == 1,
                            "Returning guest", "First-time guest")
    for field in ("hotel", "deposit_type", "market_segment", "customer_type", "country"):
        values = col(field) if field != "hotel" else h["hotel"].where(h["hotel"].notna(), col("hotel"))
        out[field] = [display_value(field, v, countries) if isinstance(v, str) and v else "Not given" for v in values]
    out["risk_band"] = risk_band(out["probability"]).to_numpy()
    out["reason"] = h["top_raising"].fillna("").astype(str).str.strip()
    out["reason_factor"] = out["reason"].str.split(":").str[0].str.strip()
    out["lowering"] = h["top_lowering"].fillna("").astype(str).str.strip() if "top_lowering" in h else ""
    contacts = [json.loads(x) if isinstance(x, str) and x else {}
                for x in (h["contact_json"] if "contact_json" in h else [None] * len(h))]
    for key in ("name", "phone", "email"):
        out[f"guest_{key}"] = [c.get(key, "") for c in contacts]
    return out


def summary(df: pd.DataFrame) -> dict:
    """Headline figures for a set of saved predictions."""
    flagged = df[df["flagged"] == 1]
    n = len(df)
    return {"bookings": n, "flagged": len(flagged), "share_flagged": len(flagged) / n if n else 0.0,
            "expected_arrivals": n - len(flagged),
            "revenue": float(df["stay_value"].sum()), "revenue_flagged": float(flagged["stay_value"].sum()),
            "nights_flagged": float(flagged["nights"].sum()),
            "avg_rate": float(df["adr"].mean()) if df["adr"].notna().any() else float("nan")}


def weekly(df: pd.DataFrame) -> pd.DataFrame:
    """One row per arrival week (Monday start): bookings, flagged, share, revenue, expected arrivals, outcomes.

    revenue is everything booked; expected_revenue and expected_adr count only the reservations not flagged as
    likely to cancel (expected_adr is empty when none of them is expected to stay)."""
    d = df.dropna(subset=["week"])
    if d.empty:
        return pd.DataFrame(columns=["week", "bookings", "flagged", "share_flagged", "expected_arrivals",
                                     "revenue", "revenue_flagged", "nights_flagged", "known", "actual_cancelled",
                                     "expected_revenue", "expected_adr"])
    g = d.groupby("week")
    flagged = d[d["flagged"] == 1].groupby("week")
    known = d.dropna(subset=["actual"]).groupby("week")
    stay = d[d["flagged"] == 0].groupby("week")
    w = pd.DataFrame({"bookings": g.size(), "flagged": g["flagged"].sum(), "revenue": g["stay_value"].sum(),
                      "revenue_flagged": flagged["stay_value"].sum(), "nights_flagged": flagged["nights"].sum(),
                      "known": known.size(), "actual_cancelled": known["actual"].sum()}).fillna(0)
    w["expected_revenue"] = stay["stay_value"].sum().reindex(w.index).fillna(0.0)
    w["expected_adr"] = (stay["stay_value"].sum() / stay["nights"].sum().where(lambda n: n > 0)).reindex(w.index)
    w["share_flagged"] = w["flagged"] / w["bookings"]
    w["expected_arrivals"] = w["bookings"] - w["flagged"]
    for c in ("bookings", "flagged", "known", "actual_cancelled", "expected_arrivals"):
        w[c] = w[c].astype(int)
    return w.reset_index().sort_values("week").reset_index(drop=True)



def monthly(df: pd.DataFrame) -> pd.DataFrame:
    """Like weekly(), one row per arrival month. Each reservation counts in the month it arrives, even when its
    arrival week starts in the month before. The month start is kept in the "week" column."""
    return weekly(df.assign(week=df["arrival"].dt.to_period("M").dt.to_timestamp()))

def breakdown(df: pd.DataFrame, column: str, top: int | None = None) -> pd.DataFrame:
    """Share flagged and revenue flagged per group of one input. With top, the smaller groups become 'Other'."""
    d = df.copy()
    if top is not None:
        keep = d[column].value_counts().head(top).index
        d[column] = d[column].where(d[column].isin(keep), "Other")
    g = d.groupby(column, observed=True, sort=False)
    out = pd.DataFrame({"bookings": g.size(), "flagged": g["flagged"].sum(),
                        "revenue_flagged": d[d["flagged"] == 1].groupby(column, observed=True)["stay_value"].sum()})
    out = out.fillna({"revenue_flagged": 0.0})
    out["share_flagged"] = out["flagged"] / out["bookings"]
    out = out.reset_index().rename(columns={column: "group"})
    out["group"] = out["group"].astype(str)
    if column in ("lead_band", "stay_band"):                    # keep the natural order of the bands
        labels = LEAD_LABELS if column == "lead_band" else STAY_LABELS
        out["order"] = out["group"].map({k: i for i, k in enumerate(labels)})
        return out.sort_values("order").drop(columns="order").reset_index(drop=True)
    return out.sort_values(["share_flagged", "bookings"], ascending=False).reset_index(drop=True)


ARRIVAL_BINS = [-np.inf, -1, 7, 30, 90, np.inf]
ARRIVAL_LABELS = ["Already arrived", "Next 7 days", "8–30 days", "31–90 days", "Later"]


def time_to_arrival(df: pd.DataFrame, today=None) -> pd.Series:
    """How soon each reservation arrives, counted from today (today itself is in the next 7 days)."""
    today = pd.Timestamp(today if today is not None else pd.Timestamp.today()).normalize()
    return pd.cut((df["arrival"] - today).dt.days, ARRIVAL_BINS, labels=ARRIVAL_LABELS).astype(str)


def in_order(table: pd.DataFrame, order: list[str]) -> pd.DataFrame:
    """A breakdown() table in a fixed order of groups (groups with no reservations left out)."""
    return table.set_index("group").reindex(order).dropna(subset=["bookings"]).reset_index()


def bands(df: pd.DataFrame) -> pd.DataFrame:
    """Reservations and booked revenue in each risk band (all four bands, even when empty)."""
    g = df.groupby("risk_band", observed=False)
    out = pd.DataFrame({"bookings": g.size(), "revenue": g["stay_value"].sum()}).reindex(BAND_LABELS).fillna(0)
    out["bookings"] = out["bookings"].astype(int)
    return out.reset_index().rename(columns={"risk_band": "band", "index": "band"})


def reason_key(df: pd.DataFrame) -> pd.Series:
    """The reason group each reservation falls in on the reasons table: the full text when the action depends on the
    value (for example 'Deposit type: No deposit'), otherwise just the factor (for example 'Guest country')."""
    return df["reason"].where(df["reason"].map(lambda r: any(r.startswith(t) for t in ACTIONS_BY_TEXT)),
                              df["reason_factor"]).rename("reason")


def reasons(df: pd.DataFrame, top: int = 8) -> pd.DataFrame:
    """Most common main reasons among flagged reservations, with the share, revenue and a suggested action."""
    f = df[(df["flagged"] == 1) & (df["reason"] != "")]
    if f.empty:
        return pd.DataFrame(columns=["reason", "bookings", "share_of_flagged", "revenue_flagged", "action"])
    key = reason_key(f)
    g = f.groupby(key)
    out = pd.DataFrame({"bookings": g.size(), "revenue_flagged": g["stay_value"].sum()}).reset_index()
    out["share_of_flagged"] = out["bookings"] / len(f)
    out["action"] = out["reason"].map(suggested_action)
    return out.sort_values("bookings", ascending=False).head(top).reset_index(drop=True)


def attention_window(df: pd.DataFrame, today=None, weeks: int = 4) -> tuple[pd.DataFrame, str]:
    """The saved predictions that need attention now: arrivals from today, or else the latest weeks with arrivals."""
    today = pd.Timestamp(today if today is not None else pd.Timestamp.today()).normalize()
    d = unique_reservations(df.dropna(subset=["arrival"]))
    upcoming = d[d["arrival"] >= today]
    if len(upcoming):
        return upcoming, "Arrivals from today"
    if d.empty:
        return d, "No saved arrival dates"
    last = d["week"].max()
    start = last - pd.Timedelta(weeks=weeks - 1)
    end = last + pd.Timedelta(days=6)
    return d[d["week"] >= start], f"No upcoming arrivals. Latest {weeks} weeks saved: {start:%d %b %Y} – {end:%d %b %Y}"


def unique_reservations(df: pd.DataFrame) -> pd.DataFrame:
    """Each reservation once: a booking saved more than once (same reference) keeps its latest save, also when its
    arrival date was moved in between (the same booking, changed; the demo of upcoming arrivals, scored again on a
    later day, moves its dates too). Saved predictions come newest first, so the first copy is the latest. Rows
    without a reference are all kept. Every page that counts reservations uses this, so the totals agree."""
    named = df["reference"].notna() & (df["reference"].astype(str).str.strip() != "")
    return df[~(named & df.duplicated(["reference"]))]


def with_follow_ups(todo: pd.DataFrame, follow_ups: pd.DataFrame | None) -> pd.DataFrame:
    """Add each flagged booking's recorded status, note, try-again date, staff name and number of calls."""
    todo = todo.assign(key=follow_up_key(todo)) if len(todo) else todo.assign(key=pd.Series(dtype=str))
    if follow_ups is None or not len(follow_ups):
        return todo.assign(status="To contact", note="", retry_on=pd.NaT, handled_by="", attempts=0)
    fu = follow_ups.assign(key=follow_ups["reference"].astype(str) + "|" + follow_ups["arrival"].astype(str))
    fu = fu.set_index("key")
    m = todo["key"].map
    get = lambda c, default: m(fu[c]) if c in fu else pd.Series(default, index=todo.index)   # noqa: E731
    return todo.assign(status=get("status", None).fillna("To contact"), note=get("note", "").fillna(""),
                       retry_on=pd.to_datetime(get("retry_on", pd.NaT)), handled_by=get("handled_by", "").fillna(""),
                       attempts=get("attempts", 0).fillna(0).astype(int))


def contact_list(df: pd.DataFrame) -> pd.DataFrame:
    """Flagged reservations, soonest arrival first and then highest risk, each listed once, with a suggested action.
    Uses the model's own flag, so a guest stays on the list (as done) after the team records a result."""
    f = unique_reservations(df[df["model_flagged" if "model_flagged" in df else "flagged"] == 1])
    f = f.sort_values(["arrival", "probability"], ascending=[True, False], na_position="last")
    return f.assign(action=f["reason"].map(suggested_action))


def plural(n, word: str) -> str:
    n = int(n)
    return f"{n} {word}" + ("" if n == 1 else ("ren" if word == "child" else "s"))


CONTACT_DAYS_BEFORE = 7                    # reconfirm about a week before arrival, sooner if already inside that week


def follow_up_key(df: pd.DataFrame) -> pd.Series:
    """How a flagged booking is identified in the follow-up log: its reference (or saved row id) and arrival date."""
    if "follow_up_ref" in df:            # the key from before a changed booking moved to its new dates
        return df["follow_up_ref"].astype(str) + "|" + df["follow_up_arrival"].astype(str)
    ref = df["reference"].where(df["reference"].notna() & (df["reference"].astype(str).str.strip() != ""))
    ref = ref.fillna("#" + df["id"].astype(str)) if "id" in df else ref.fillna("")
    return ref.astype(str) + "|" + df["arrival"].dt.strftime("%Y-%m-%d").fillna("")


def schedule(df: pd.DataFrame, today=None) -> pd.DataFrame:
    """Add the date to contact each guest by and a plain priority label."""
    today = pd.Timestamp(today or pd.Timestamp.today()).normalize()
    by = (df["arrival"] - pd.Timedelta(days=CONTACT_DAYS_BEFORE)).clip(lower=today)
    days = (df["arrival"] - today).dt.days
    priority = np.select([days < 0, days <= CONTACT_DAYS_BEFORE, days <= CONTACT_DAYS_BEFORE + 7],
                         ["Arrival passed", "Contact today", "This week"], "Later")
    return df.assign(contact_by=by.where(days >= 0), priority=np.where(df["arrival"].isna(), "No date", priority))


QUEUES = ["Overdue", "Today", "This week", "Later", "Past arrivals", "Done"]
OPEN = ("To contact", "No answer, try again")


def queue(df: pd.DataFrame, today=None) -> pd.DataFrame:
    """Put each flagged booking in a work queue, from its status and the day it is due.

    Due is the try-again date after an unanswered call, otherwise the contact date (7 days before arrival). A booking
    whose due day has passed while the guest has not yet arrived is overdue. Bookings with a recorded result are done.
    Open bookings whose arrival has passed go to Past arrivals."""
    today = pd.Timestamp(today or pd.Timestamp.today()).normalize()
    retry = df["retry_on"] if "retry_on" in df else pd.Series(pd.NaT, index=df.index)
    status = df["status"] if "status" in df else pd.Series("To contact", index=df.index)
    planned = df["arrival"] - pd.Timedelta(days=CONTACT_DAYS_BEFORE)
    due = pd.to_datetime(retry.where((status == "No answer, try again") & retry.notna(), planned))
    q = np.select([~status.isin(OPEN), df["arrival"].isna() | (df["arrival"] < today), due < today, due == today,
                   due <= today + pd.Timedelta(days=7)],
                  ["Done", "Past arrivals", "Overdue", "Today", "This week"], "Later")
    return df.assign(due=due, queue=q)


def results(df: pd.DataFrame) -> dict:
    """What the follow-up achieved: guests reached and the stay value confirmed, changed or released for resale."""
    s, v = df["status"], df["stay_value"].fillna(0)
    out = {"flagged": len(df), "contacted": int((s != "To contact").sum()),
           "reached": int(s.isin(["Confirmed, will arrive", "Changed the booking", "Guest will cancel"]).sum()),
           "no_answer": int((s == "No answer, try again").sum())}
    for name, status in [("confirmed", "Confirmed, will arrive"), ("changed", "Changed the booking"),
                         ("cancel", "Guest will cancel")]:
        out[name], out[f"{name}_value"] = int((s == status).sum()), float(v[s == status].sum())
    return out


def short_reason(reason: str) -> str:
    """'Lead time (days before arrival): 178' → 'Lead time: 178', for a narrow table column."""
    if not isinstance(reason, str) or ":" not in reason:
        return reason or "—"
    factor, value = reason.split(":", 1)
    return f"{factor.split(' (')[0]}:{value}"


def messages(rec: dict, reference: str, name: str, arrival, nights) -> dict:
    """A short email and a text message for guests who do not answer the phone."""
    hotel = rec.get("hotel", "the hotel")
    when = f"{arrival:%A %d %B %Y}" if pd.notna(arrival) else "your arrival date"
    who = f"Dear {name}" if name else "Dear guest"
    stay = plural(nights or 0, "night")
    email = (f"Subject: Your stay at the {hotel}, booking {reference}\n\n{who},\n\nWe are looking forward to welcoming "
             f"you on {when} for {stay}. Could you please reply to confirm that your plans are unchanged? If you need "
             "to change your dates, we will gladly help.\n\nIf there is anything we can prepare for you, such as a room "
             f"or bed preference or your arrival time, just let us know.\n\nKind regards,\nReservations team, {hotel}")
    text = (f"Hello{' ' + name if name else ''}, this is the {hotel}. We look forward to your stay from {when} "
            f"({stay}, booking {reference}). Please reply YES to confirm, or let us know if your plans have changed.")
    return {"email": email, "text": text}


def call_plan(rec: dict, reason: str, nights, arrival, reference: str, name: str = "") -> dict:
    """What the reservations team should do about one flagged booking: a short list of steps and a call script.

    Built from the booking itself and its main reason. The steps are rules from patterns in past bookings, not
    something the model learned, so they are suggestions for the team to judge."""
    steps = [suggested_action(reason)]
    def add(text):
        if text not in steps:
            steps.append(text)
    lead = rec.get("lead_time") or 0
    # one guarantee step, not three: the reason's own action may already ask for it
    prev = int(rec.get("previous_cancellations") or 0)
    before = f"The guest has cancelled {plural(prev, 'booking')} before." if prev else ""
    if "guarantee" in steps[0]:
        if before:
            steps[0] = f"{steps[0]} {before}"
    elif rec.get("deposit_type") == "No Deposit" or prev:
        add(" ".join(x for x in ["Ask for a card guarantee or offer a prepaid rate.", before] if x))
    if lead > 90:
        add(f"Booked {int(lead)} days ahead, so plans may have changed: ask directly whether the dates still suit.")
    if (rec.get("total_of_special_requests") or 0) == 0:
        add("Ask about room, bed or arrival-time preferences. Guests who make a request cancel less often.")
    if rec.get("market_segment") == "Online TA":
        add("If the guest does not answer, check the booking with the online travel agent.")
    if rec.get("market_segment") == "Groups":
        add("Check the rooming list and release date with the group organiser.")
    add("If the guest cancels, release the room for resale and record it here.")
    guests = int((rec.get("adults") or 0) + (rec.get("children") or 0) + (rec.get("babies") or 0))
    when = f"{arrival:%A %d %B %Y}" if pd.notna(arrival) else "your arrival date"
    who = f"Hello {name}" if name else "Hello"
    script = (f"{who}, this is the reservations team at the {rec.get('hotel', 'hotel')}. I am calling about your "
              f"booking {reference}, arriving {when} for {plural(nights or 0, 'night')}, {plural(guests, 'guest')}. We would like "
              "to confirm your stay and ask if there is anything we can prepare for you before you arrive.")
    return {"steps": steps[:5], "script": script}


def outcome_check(df: pd.DataFrame) -> dict | None:
    """Predicted against actual for saved predictions whose real outcome is known."""
    k = df.dropna(subset=["actual"])
    if k.empty:
        return None
    y, p = k["actual"].astype(int).to_numpy(), k["flagged"].to_numpy()
    tp, fp = int(((y == 1) & (p == 1)).sum()), int(((y == 0) & (p == 1)).sum())
    fn, tn = int(((y == 1) & (p == 0)).sum()), int(((y == 0) & (p == 0)).sum())
    return {"known": len(k), "predicted_share": float(p.mean()), "actual_share": float(y.mean()),
            "accuracy": (tp + tn) / len(k), "f1": 2 * tp / max(2 * tp + fp + fn, 1),
            "tp": tp, "fp": fp, "fn": fn, "tn": tn}
