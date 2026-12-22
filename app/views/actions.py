"""Guest follow-up – which guests to contact, by when, and what to do. Each flagged booking opens a guest file with its
details, why it is at risk, the steps to take and a call script, and the team records what happened."""
import sys as _sys, pathlib as _pl  # make app/common.py importable however the page is launched
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))

import json
from html import escape

import pandas as pd
import streamlit as st

from common import (card_title, convert_euro_text, dash, data_stamp, euros, get_countries, get_model, icon, kpis, money_view,
                    page_header, prediction_filters, saved_predictions, section)
from hotelsight import batch, history, insights
from hotelsight.contract import FRIENDLY_NAME, MODEL_FIELDS, display_value

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
off = {"delta_color": "off", "delta_arrow": "off", "border": True}

page_header("Current prediction", "Guest follow-up",
            "A daily work queue of flagged guests: who is due, why they are flagged, what to say, and what "
            "happened.")
data_stamp(current_only=True)

h, data = saved_predictions()
if data is None:
    st.info("No saved predictions yet. Check a reservation or upload a file first, and the guest follow-up appears here.",
            icon=":material/checklist:")
    st.stop()

_, sel, _ = prediction_filters(data, "act")
ss = st.session_state
todo = insights.schedule(insights.contact_list(sel))
todo = insights.with_follow_ups(todo, history.follow_ups())
todo = insights.queue(todo)

with st.container(key="card_act_more"):
    c1, c2 = st.columns([1.5, 1.4])        # the property is chosen in the filter bar above
    bands = c1.multiselect("Risk band", insights.BAND_LABELS[2:], default=insights.BAND_LABELS[2:], key="act_bands",
                           help="Reservations from 50% are flagged as likely to cancel.")
    reasons = ["All reasons"] + sorted(r for r in todo["reason_factor"].unique() if r)
    reason = c2.selectbox("Main reason", reasons, key="act_reason", format_func=convert_euro_text)
if bands:
    todo = todo[todo["risk_band"].astype(str).isin(bands)]
if reason != "All reasons":
    todo = todo[todo["reason_factor"] == reason]

# Past arrivals only count as work when nothing upcoming was saved (for example only past test bookings), so the
# page can still be tried out.
ahead = todo["queue"].isin(["Overdue", "Today", "This week", "Later"])
upcoming = bool(ahead.any())
if upcoming:   # the same window as the Overview: guests arriving from today, done or not
    todo = todo[todo["arrival"] >= pd.Timestamp.today().normalize()]
todo["open"] = todo["queue"] != "Done"
open_ = todo[todo["open"]]
counts = todo["queue"].value_counts()

k = kpis("act", ["call", "alarm", "payments", "task_alt"], {0: "coral", 1: "coral", 2: "coral", 3: "slate"})
k[0].metric("Guests to contact", f"{len(open_):,}", f"{counts.get('Overdue', 0):,} overdue", **off)
k[1].metric("Due today", f"{counts.get('Today', 0):,}", "contact these first", **off)
k[2].metric("Stay value at risk", euros(open_["stay_value"].sum()), "of the guests still to contact", **off)
needs = len(todo)
done_n = int((todo["queue"] == "Done").sum())
res = insights.results(todo)                                   # the same guests, for the results row below
k[3].metric("Followed up", f"{done_n:,} of {needs:,}",
            f"result recorded · {res['no_answer']:,} no answer yet" if needs else "nothing flagged", **off)

# ------------------------------------------------------------------ the queue
section("Work queue", "Work down a queue: open a guest, contact them, record the result, and move to the next")
shown = [q for q in insights.QUEUES if q != "Past arrivals" or not upcoming]
first = next((q for q in shown if q != "Done" and counts.get(q, 0)), "Done")
if ss.get("act_queue") not in shown:
    ss["act_queue"] = first
q_now = st.segmented_control("Queue", shown, key="act_queue", label_visibility="collapsed",
                             format_func=lambda q: f"{q}  {counts.get(q, 0):,}") or first
rows_q = todo[todo["queue"] == q_now]
if q_now == "Done":
    rows_q = rows_q.sort_values("arrival")
NOTE = {"Overdue": "The contact date has passed and the guest has not arrived yet. Contact them now.",
        "Today": "Due today: 7 days before arrival, or a try-again date set after an unanswered call.",
        "This week": "Due in the next 7 days.", "Later": "Due later. Nothing to do yet.",
        "Past arrivals": "No upcoming arrivals in this selection, so the past ones are listed. Upload upcoming "
                         "reservations to get a real call list.",
        "Done": "Guests with a recorded result: confirmed, changed or cancelling."}
if rows_q.empty:
    st.info(f"Nothing in {q_now.lower()} for these filters.", icon=":material/task_alt:")
else:
    today = pd.Timestamp.today().normalize()

    def due_text(d):
        if pd.isna(d):
            return "—"
        n = (d - today).days
        return "Today" if n == 0 else (f"{-n} day{'s' if n != -1 else ''} late" if n < 0 else f"In {n} day{'s' if n != 1 else ''}")

    table = pd.DataFrame({
        "Due": rows_q["due"].map(due_text) if q_now not in ("Done", "Past arrivals") else rows_q["due"].dt.strftime("%d %b %Y"),
        "Arrival": rows_q["arrival"].dt.strftime("%d %b %Y"), "Reference": dash(rows_q["reference"]),
        "Guest": rows_q["guest_name"].replace("", "—"), "Risk": rows_q["probability"] * 100,
        "Main reason": rows_q["reason"].map(convert_euro_text).map(insights.short_reason),
        "Calls": rows_q["attempts"], "Status": rows_q["status"], "Stay value (EUR)": rows_q["stay_value"],
        "Property": rows_q["hotel"]})
    view, cfg = money_view(table, ["Stay value (EUR)"])
    ss.setdefault("act_tk", 0)
    keys = list(rows_q["key"])
    with st.container(key="card_act_table"):
        event = st.dataframe(view, hide_index=True, width="stretch", height=min(38 + 35 * len(view), 385),
                             on_select="rerun", selection_mode="single-row", key=f"act_table_{ss.act_tk}",
                             column_config={**cfg,
                                            "Risk": st.column_config.ProgressColumn(format="%.0f%%", min_value=0,
                                                                                    max_value=100, width=90),
                                            "Calls": st.column_config.NumberColumn(width="small",
                                                                                   help="Contact attempts recorded"),
                                            "Main reason": st.column_config.TextColumn(width="medium")})
        st.caption(NOTE[q_now] + " Select a row to open the guest file. A booking saved more than once is listed once.")
    picked = getattr(getattr(event, "selection", None), "rows", None)
    if picked:
        ss["act_current"] = keys[min(picked[0], len(keys) - 1)]
    current = ss.get("act_current") if ss.get("act_current") in keys else keys[0]
    pos = keys.index(current)
    g = rows_q.iloc[pos]

    def go(key):
        """Open another guest: remember it and clear the table selection so it does not win on the next run."""
        ss["act_current"] = key
        ss["act_tk"] = ss.get("act_tk", 0) + 1

    rec = json.loads(h.loc[g.name, "inputs_json"] or "{}")
    countries = get_countries()
    named = isinstance(g["reference"], str) and g["reference"].strip()
    ref = g["reference"] if named else f"Saved check #{g['id']}"
    nights = int(g["nights"]) if pd.notna(g["nights"]) else 0
    departure = g["arrival"] + pd.Timedelta(days=nights) if pd.notna(g["arrival"]) else pd.NaT
    plan = insights.call_plan(rec, g["reason"], nights, g["arrival"], ref, g["guest_name"])
    msgs = insights.messages(rec, ref, g["guest_name"], g["arrival"], nights)

    def chip(text, kind=""):
        return f'<span class="hs-chip {kind}">{escape(str(text))}</span>'


    def kv(pairs):
        """Label and value pairs as a two-pair-per-row table, easy to scan."""
        cells = [f"<th>{escape(a)}</th><td>{escape(str(b))}</td>" for a, b in pairs]
        if len(cells) % 2:
            cells.append("<th></th><td></td>")
        rows = "".join(f"<tr>{cells[i]}{cells[i + 1]}</tr>" for i in range(0, len(cells), 2))
        return f'<div class="hs-detail-wrap"><table class="hs-detail">{rows}</table></div>'


    def value(field):
        return convert_euro_text(display_value(field, rec.get(field), countries)) if field in rec else "not given"

    # ------------------------------------------------------------------ the guest file
    section("Guest file", f"Guest {pos + 1} of {len(keys)} in {q_now.lower()}")
    nav1, nav2, _ = st.columns([1, 1, 4])
    nav1.button("Previous guest", icon=":material/arrow_back:", width="stretch", disabled=pos == 0,
                on_click=go, args=(keys[pos - 1] if pos else current,), key="act_prev")
    nav2.button("Next guest", icon=":material/arrow_forward:", width="stretch", disabled=pos >= len(keys) - 1,
                on_click=go, args=(keys[pos + 1] if pos < len(keys) - 1 else current,), key="act_next")
    left, right = st.columns([1.3, 1], gap="medium")
    with left.container(key="card_act_guest", height="stretch"):
        due_chip = (chip(due_text(g["due"]), "risk" if q_now == "Overdue" else "")
                    if q_now not in ("Done", "Past arrivals") else "")
        st.html(f'<div class="hs-guest"><h3>{escape(ref)}</h3>'
                + (f'<span class="who">{escape(g["guest_name"])}</span>' if g["guest_name"] else "")
                + chip(f"{g['probability']:.0%} risk", "risk") + due_chip + chip(g["status"]) + "</div>")
        st.html('<div class="hs-sub">Contact</div>')
        if g["guest_phone"] or g["guest_email"]:
            st.html('<div class="hs-contact">'
                    + (f'<span>{icon("call")}{escape(g["guest_phone"])}</span>' if g["guest_phone"] else "")
                    + (f'<span>{icon("mail")}{escape(g["guest_email"])}</span>' if g["guest_email"] else "") + "</div>")
        else:
            st.html('<div class="hs-contact none">No contact details were uploaded for this booking. Find the guest '
                    "by the booking reference in the hotel's reservation system, or add guest_name, guest_phone and "
                    "guest_email columns to the upload to show them here.</div>")
        kids = int((rec.get("children") or 0) + (rec.get("babies") or 0))
        guests = insights.plural(rec.get("adults") or 0, "adult") + (f", {insights.plural(kids, 'child')}" if kids else "")
        st.html('<div class="hs-sub">Booking</div>' + kv([
            ("Arrival", f"{g['arrival']:%a %d %b %Y}" if pd.notna(g["arrival"]) else "—"),
            ("Departure", f"{departure:%a %d %b %Y}" if pd.notna(departure) else "—"),
            ("Nights", nights), ("Guests", guests), ("Meal", value("meal")),
            ("Room rate", value("adr") + " per night" if rec.get("adr") is not None else "—"),
            ("Stay value", euros(g["stay_value"]) if pd.notna(g["stay_value"]) else "—"),
            ("Booked", f"{int(rec.get('lead_time') or 0)} days before arrival"),
            ("Deposit", value("deposit_type")), ("Booking source", value("market_segment")),
            ("Customer type", value("customer_type")), ("Country", value("country")),
            ("Travel agent", value("has_travel_agent")), ("Repeat guest", value("is_repeated_guest")),
            ("Past cancellations", value("previous_cancellations"))]))
        with st.expander("More booking details"):                 # rarely needed on a call
            st.html(kv([("Special requests", value("total_of_special_requests")),
                        ("Parking spaces", value("required_car_parking_spaces"))]))
        if set(MODEL_FIELDS) <= set(rec):                        # every saved check or upload has all 24
            model = get_model()
            _, contrib = model.fast_contributions(model.frame(rec))
            c = contrib.iloc[0]
            items = ([("up", "arrow_upward", f) for f in c.sort_values(ascending=False).index[:3] if c[f] > 0]
                     + [("down", "arrow_downward", f) for f in c.sort_values().index[:2] if c[f] < 0])
            st.html('<div class="hs-sub">Why it is flagged</div><ul class="hs-why">' + "".join(
                f'<li class="{cls}">{icon(ic)}<span>{escape(convert_euro_text(FRIENDLY_NAME[f]))}: <b>{escape(value(f))}</b> '
                f'{"raises" if cls == "up" else "lowers"} the risk</span></li>' for cls, ic, f in items) + "</ul>")
        log = history.contact_log(*g["key"].split("|", 1))
        st.html('<div class="hs-sub">Contact history</div>' + (
            '<ul class="hs-log">' + "".join(
                f'<li><span class="when">{r.created_at:%d %b %Y, %H:%M}</span><span class="what"><b>{escape(r.status)}</b>'
                + (f' · try again {r.retry_on:%d %b}' if pd.notna(r.retry_on) else "")
                + (f' · by {escape(r.handled_by)}' if r.handled_by else "")
                + "".join(f" · {escape(k_)}: {escape(str(v_))}" for k_, v_ in (r.details or {}).items())
                + (f'<br><span class="note">{escape(r.note)}</span>' if r.note else "") + "</span></li>"
                for r in log.itertuples()) + "</ul>"
            if len(log) else '<div class="hs-contact none">No contact recorded yet.</div>'))

    with right.container(key="card_act_plan", height="stretch"):
        st.html(card_title("Recommended steps") + '<ol class="hs-steps">'
                + "".join(f"<li>{escape(s)}</li>" for s in plan["steps"]) + "</ol>")
        st.html('<div class="hs-sub">What to say</div>')
        with st.container(key="act_msgs"):
            t1, t2, t3 = st.tabs(["Call script", "Email", "Text message"])
            t1.html(f'<div class="hs-script">{escape(plan["script"])}</div>')
            t2.code(msgs["email"], language=None, wrap_lines=True)
            t3.code(msgs["text"], language=None, wrap_lines=True)
        st.html('<div class="hs-sub">Record the result</div>')
        k_ = g["key"]
        with st.container(key="act_record"):
            status = st.selectbox("Result", history.FOLLOW_UP_STATUSES,
                                  index=history.FOLLOW_UP_STATUSES.index(g["status"]), key=f"fu_status_{k_}")
            if status == "No answer, try again":
                st.date_input("Try again on", value=today + pd.Timedelta(days=1), min_value=today,
                                      key=f"fu_retry_{k_}", format="DD/MM/YYYY",
                                      help="The guest comes back into the queue on this day.")
            elif status == "Confirmed, will arrive":
                st.checkbox("Deposit or card guarantee taken", key=f"fu_dep_{k_}")
            elif status == "Changed the booking":
                a1, a2 = st.columns(2)
                a1.date_input("New arrival", value=g["arrival"], key=f"fu_na_{k_}", format="DD/MM/YYYY")
                a2.date_input("New departure", value=departure, key=f"fu_nd_{k_}", format="DD/MM/YYYY")
            elif status == "Guest will cancel":
                st.html(f'<div class="hs-note">{icon("info")}<span>Release the room for resale: '
                        f'<b>{euros(g["stay_value"]) if pd.notna(g["stay_value"]) else "—"}</b> of stay value, '
                        f'{insights.plural(nights, "night")}.</span></div>')
                st.checkbox("Room released for resale", key=f"fu_rel_{k_}")
            st.text_input("Handled by", value=ss.get("act_handler", ""), key=f"fu_who_{k_}",
                                placeholder="Your name")
            st.text_area("Note", value=g["note"], key=f"fu_note_{k_}", height=72,
                                placeholder="For example: called at 10:30, guest confirmed, asked for a late check-in.")

            def save(then_next: bool):
                # read the widgets from session state: a note typed just before the click is not in this run yet
                v = lambda name, default=None: ss.get(f"fu_{name}_{k_}", default)
                status_ = v("status", status)
                det = {}
                if status_ == "Confirmed, will arrive" and v("dep"):
                    det["Guarantee"] = "taken"
                elif status_ == "Changed the booking" and v("na") and v("nd"):
                    det["New dates"] = f"{v('na'):%d %b %Y} – {v('nd'):%d %b %Y}"
                elif status_ == "Guest will cancel" and v("rel"):
                    det["Room"] = "released"
                r, a = k_.split("|", 1)
                who = v("who", "")
                history.set_follow_up(r, a, status_, v("note", ""), handled_by=who, details=det,
                                      retry_on=v("retry") if status_ == "No answer, try again" else None)
                ss["act_handler"] = who
                st.toast(f"Saved: {ref} – {status}", icon=":material/check_circle:")
                rest = [x for x in keys if x != k_]
                if then_next and rest:
                    go(keys[pos + 1] if pos < len(keys) - 1 else rest[0])
                else:
                    go(k_)

            b1, b2 = st.columns(2)
            b1.button("Save", icon=":material/save:", width="stretch", key="act_save", on_click=save, args=(False,))
            b2.button("Save and next guest", type="primary", icon=":material/skip_next:", width="stretch",
                      key="act_save_next", on_click=save, args=(True,), disabled=len(keys) < 2)
        st.caption("The steps and messages are rules based on patterns in past bookings, for the team to judge.")

# ------------------------------------------------------------------ results
section("Follow-up results", "What the contacts achieved, for the flagged guests in the filters")
r = kpis("act_res", ["verified", "edit_calendar", "sell"], {})     # guests reached is the Followed up card above
r[0].metric("Confirmed", euros(res["confirmed_value"]), f"{insights.plural(res['confirmed'], 'guest')} will arrive", **off,
            help="Stay value of the guests who confirmed they will arrive.")
r[1].metric("Booking changed", euros(res["changed_value"]), f"{insights.plural(res['changed'], 'guest')} changed their dates", **off,
            help="Original stay value of the bookings the guests changed.")
r[2].metric("Released for resale", euros(res["cancel_value"]), f"{insights.plural(res['cancel'], 'guest')} will cancel", **off,
            help="Stay value of the rooms released early because the guest said they will cancel, so they can be "
                 "sold again.")
st.caption("These figures come only from the results the team recorded here, not from the model.")

# ------------------------------------------------------------------ export
export = pd.DataFrame({
    "Queue": todo["queue"], "Due": todo["due"].dt.strftime("%Y-%m-%d"),
    "Arrival": todo["arrival"].dt.strftime("%Y-%m-%d"), "Reference": dash(todo["reference"]),
    "Guest name": todo["guest_name"], "Phone": todo["guest_phone"], "Email": todo["guest_email"],
    "Risk": todo["probability"].round(4), "Risk band": todo["risk_band"].astype(str),
    "Main reason": todo["reason"], "Suggested action": todo["action"], "Status": todo["status"],
    "Calls": todo["attempts"], "Try again on": todo["retry_on"].dt.strftime("%Y-%m-%d"),
    "Handled by": todo["handled_by"], "Note": todo["note"],
    "Stay value (EUR)": todo["stay_value"], "Property": todo["hotel"], "Booking source": todo["market_segment"]})
d1, d2, _ = st.columns([0.6, 1, 1.4], vertical_alignment="bottom")
fmt = d1.selectbox("File type", ["Excel", "CSV"], key="act_fmt")
if fmt == "Excel":
    d2.download_button("Download the call list", batch.to_excel({"Call list": export}),
                       file_name="HotelSight_call_list.xlsx", mime=XLSX, icon=":material/download:", width="stretch",
                       key="act_xlsx")
else:
    d2.download_button("Download the call list", export.to_csv(index=False).encode("utf-8-sig"),
                       file_name="HotelSight_call_list.csv", mime="text/csv", icon=":material/download:",
                       width="stretch", key="act_csv")
