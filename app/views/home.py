"""Overview – the hotel at a glance: four numbers, two trends and who to contact now. Details live on the linked pages."""
import sys as _sys, pathlib as _pl  # make app/common.py importable however the page is launched
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))

from html import escape

import altair as alt
import pandas as pd
import streamlit as st

from common import (card_title, data_stamp, DATA_CURRENT, DATA_HISTORY, OUTCOME, base_chart, booking_history, chart_card, convert_euro_text,
                    currency_code, dash, euros, icon, kpis, money_formatter, money_short, money_view, nav_link, page_header, pct, styled,
                    saved_predictions, section, show_chart, to_display)
from hotelsight import analytics, batch, history, insights, summary

off = {"delta_color": "off", "delta_arrow": "off", "border": True}
code = currency_code()

head, actions = st.columns([2, 1.45], vertical_alignment="bottom")
with head:
    page_header("Overview", "Hotel performance and cancellation risk",
                "Revenue, cancellation risk and today's priorities.")
with actions, st.container(key="ov_actions", horizontal=True, gap="small", horizontal_alignment="right"):
    with st.container(key="ov_primary", width="content"):
        nav_link("views/predict.py", "Check a reservation", ":material/event_available:")
    with st.container(width="content"):
        nav_link("views/batch.py", "Upload reservations", ":material/upload_file:")

mode = st.segmented_control("Data", [DATA_HISTORY, DATA_CURRENT], default=DATA_HISTORY, key="ov_mode",
                            label_visibility="collapsed",
                            help="Booking history dataset: real results of past bookings. Current predicted bookings: "
                                 "expected results of the reservations you checked or uploaded.") or DATA_HISTORY
data_stamp()

# ------------------------------------------------------------------ data
d = booking_history()
m = analytics.monthly(d)
last = m.iloc[-1]
year_ago = m[m["month"] == last["month"] - pd.DateOffset(years=1)]
ya = year_ago.iloc[0] if len(year_ago) else None
h, data = saved_predictions()
window, label, contact, s = None, "", pd.DataFrame(), None
if data is not None:
    window, label = insights.attention_window(data)
    s = insights.summary(window) if len(window) else insights.summary(data.iloc[0:0])
    contact = insights.contact_list(window)
very_high = contact[contact["probability"] >= .70] if len(contact) else contact
dc = analytics.from_predictions(h) if (mode == DATA_CURRENT and h is not None) else pd.DataFrame()
current = analytics.summary(dc) if len(dc) else None
if mode == DATA_CURRENT:
    st.session_state["perf_mode"] = DATA_CURRENT          # open the performance page on the same data


def vs(now, before, pts=False):
    if before is None or before != before or before == 0:
        return None
    return f"{(now - before) * 100:+.1f} pts vs last year" if pts else f"{(now - before) / before:+.1%} vs last year"


def short(view: pd.DataFrame) -> pd.DataFrame:
    """Compact column names for the small summary tables, so they fit a half-width card."""
    return view.rename(columns=lambda c: c.replace("Likely to cancel %", "Share %").replace("Revenue at risk", "At risk"))


def booking_summary_view(bs: dict):
    """Current predicted bookings: everything on the books summarised for the manager, with a printable report."""
    head_l, head_r = st.columns([3, 1.3], vertical_alignment="bottom")
    with head_l:
        section("Booking summary", f"{bs['label']}: {bs['first']:%d %b %Y} – {bs['last']:%d %b %Y}")
    with head_r, st.container(horizontal=True, gap="small", horizontal_alignment="right", key="ov_sum_dl"):
        stamp = pd.Timestamp.now().strftime("%Y-%m-%d")
        fmt = money_formatter()                               # the files are made only when a button is clicked
        st.download_button("PDF report", lambda: summary.pdf_report(bs, fmt), file_name=f"HotelSight_booking_summary_{stamp}.pdf",
                           mime="application/pdf", icon=":material/picture_as_pdf:", key="ov_sum_pdf",
                           help="A one-page summary for a morning meeting or the owner.")
        st.download_button("Excel", lambda: summary.excel_report(bs, batch.to_excel),
                           file_name=f"HotelSight_booking_summary_{stamp}.xlsx", icon=":material/table_view:",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="ov_sum_xlsx",
                           help="The summary, arrivals by week and property, and the guests to contact.")

    # row 1: the money
    k = kpis("ov_sum_money", ["payments", "money_off", "savings", "sell"], {1: "coral"})
    k[0].metric("Booked room revenue", euros(bs["revenue"]), f"{bs['nights']:,.0f} room nights", **off,
                help="Room rate × nights of every reservation on the books.")
    k[1].metric("Revenue at risk", euros(bs["revenue_flagged"]),
                f"{bs['share_revenue_flagged']:.0%} of booked · {bs['flagged']:,} reservations", **off,
                help="Room rate × nights of the reservations flagged as likely to cancel. Not a forecast of lost revenue.")
    k[2].metric("Expected room revenue", euros(bs["expected_revenue"]), "after likely cancellations", **off,
                help="Booked room revenue minus the revenue at risk: a planning estimate, not a forecast.")
    k[3].metric("Expected ADR", euros(bs["expected_adr"]), "per room night expected", **off,
                help="Expected room revenue divided by the room nights expected to stay.")
    # row 2: rooms, risk and the team's work
    k = kpis("ov_sum_ops", ["luggage", "event_busy", "bed", "call"], {1: "coral", 3: "coral"})
    k[0].metric("Reservations", f"{bs['reservations']:,}", f"{bs['guests']:,} guests", **off)
    if bs["history_rate"] is not None:
        k[1].metric("Likely to cancel", pct(bs["share_flagged"]),
                    f"{(bs['share_flagged'] - bs['history_rate']) * 100:+.1f} pts vs usual for these months",
                    delta_color="inverse", border=True,
                    help=f"In the booking history, {bs['history_rate']:.1%} of bookings arriving in the same months "
                         "were cancelled.")
    else:
        k[1].metric("Likely to cancel", pct(bs["share_flagged"]), f"{bs['flagged']:,} reservations", **off)
    k[2].metric("Room nights expected", f"{bs['nights_expected']:,.0f}", f"of {bs['nights']:,.0f} booked", **off)
    k[3].metric("Guests to contact", f"{bs['to_contact']:,}",
                f"{bs['overdue']:,} overdue · {bs['due_today']:,} due today · {bs['followed_up']:,} of "
                f"{bs['flagged_total']:,} followed up", **off,
                help="Flagged guests with no result recorded yet, the same list as the Action list. Overdue: the "
                     "contact date (7 days before arrival) has passed.")

    # row 3: when, and where the risk is
    left, right = st.columns([1.25, 1], gap="medium")
    with left:
        hz = bs["horizons"]
        first = hz.iloc[0] if len(hz) else None
        answer = (f"<b>{first['When']}</b>: <b>{int(first['Arrivals'])} arrivals</b>, {int(first['Likely to cancel'])} "
                  f"likely to cancel ({money_short(first['Revenue at risk (EUR)'])} at risk)." if first is not None
                  else None)
        with chart_card("card_ov_when", "Arrivals by time to arrival", answer, "risk"):
            if len(hz):
                view, _ = money_view(hz.drop(columns=["Expected revenue (EUR)"]), ["Revenue at risk (EUR)"])
                st.dataframe(styled(short(view)), hide_index=True, width="stretch")
            w = bs["weekly"]
            if len(w):
                long = pd.concat([w.assign(Prediction="Likely to cancel", count=w["flagged"]),
                                  w.assign(Prediction="Likely to stay", count=w["bookings"] - w["flagged"])])
                show_chart(base_chart(alt.Chart(long).mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
                    x=alt.X("yearmonthdate(week):O", title=None,
                            axis=alt.Axis(format="%d %b", formatType="time", labelAngle=0, labelOverlap="greedy")),
                    y=alt.Y("count:Q", title="Arrivals"),
                    color=alt.Color("Prediction:N", scale=OUTCOME, legend=alt.Legend(orient="top", title=None)),
                    order=alt.Order("Prediction:N"),
                    tooltip=[alt.Tooltip("week:T", title="Week of", format="%d %b %Y"), "Prediction:N",
                             alt.Tooltip("count:Q", title="Reservations")]).properties(height=170)))
            notes = []
            if bs["busiest_week"] is not None:
                notes.append(f"Busiest week: {bs['busiest_week']['week']:%d %b %Y} "
                             f"({int(bs['busiest_week']['expected_arrivals'])} expected arrivals)")
            if bs["busiest_night"] is not None:
                notes.append(f"busiest night: {bs['busiest_night']['night']:%a %d %b %Y} "
                             f"({int(bs['busiest_night']['rooms'])} rooms expected)")
            if notes:
                st.caption(". ".join(n[0].upper() + n[1:] for n in notes) + ".")
            nav_link("views/insights.py", "Open the risk outlook", ":material/analytics:")
    with right, st.container(key="card_ov_where", height="stretch"):
        st.html(card_title("Risk concentration"))
        if len(bs["properties"]):
            view, _ = money_view(bs["properties"].drop(columns=["Expected revenue (EUR)", "Likely to cancel"]),
                                 ["Revenue at risk (EUR)"])
            st.dataframe(styled(short(view)), hide_index=True, width="stretch")
        points = []
        for name, g in bs["riskiest"].items():
            if g and name != "Guest country":
                points.append(f'<span class="hs-it">Riskiest {name.lower()}</span><span class="hs-id">'
                              f"<b>{escape(g['group'])}</b>: {g['share']:.0%} likely to cancel "
                              f"({g['flagged']} of {g['bookings']}).</span>")
        if bs["riskiest_week"] is not None:
            rw = bs["riskiest_week"]
            points.append(f'<span class="hs-it">Riskiest week</span><span class="hs-id"><b>{rw["week"]:%d %b %Y}</b>: '
                          f"{int(rw['flagged'])} of {int(rw['bookings'])} likely to cancel.</span>")
        st.html('<div class="hs-alerts">' + "".join(
            f'<div class="hs-alert risk">{icon("warning")}<span>{p}</span></div>' for p in points) + "</div>")
        nav_link("views/performance_hotel.py", "Open hotel performance", ":material/trending_up:")

    # row 4: act now
    section("Act now", "Who to contact first, and what to do")
    left, right = st.columns([1.6, 1], gap="medium")
    with left.container(key="card_ov_contact", height="stretch"):
        st.html(card_title("Priority contacts"))
        top5 = bs["contact"].head(5)
        if top5.empty:
            st.caption("Every flagged guest has been followed up.")
        else:
            view, cfg = money_view(pd.DataFrame({
                "Reference": dash(top5["reference"]), "Contact by": top5["contact_by"].dt.strftime("%d %b %Y"),
                "Risk": top5["probability"] * 100, "Stay value": top5["stay_value"],
                "Suggested action": top5["action"].map(convert_euro_text)}), ["Stay value"])
            st.dataframe(view, hide_index=True, width="stretch", column_config={
                **cfg, "Risk": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100, width=100),
                "Suggested action": st.column_config.TextColumn(width="large")})
        nav_link("views/actions.py", f"Open the action list ({bs['to_contact']:,} to contact)", ":material/checklist:")
    with right.container(key="card_ov_todo", height="stretch"):
        st.html(card_title("Recommended actions"))
        items = [f'<span class="hs-it">{escape(convert_euro_text(r["reason"]))}<small>{int(r["bookings"])} reservations</small></span>'
                 f'<span class="hs-id">{escape(r["action"])}</span>' for _, r in bs["reasons"].iterrows()]
        done = bs["followed_up"] / bs["flagged_total"] if bs["flagged_total"] else 0
        items.append(f'<span class="hs-it">Follow-up</span><span class="hs-id">{bs["followed_up"]:,} of '
                     f'{bs["flagged_total"]:,} flagged guests done ({done:.0%}).</span>')
        st.html('<div class="hs-alerts">' + "".join(
            f'<div class="hs-alert info">{icon("task_alt")}<span>{t}</span></div>' for t in items) + "</div>")
    st.caption("Expected results: a reservation at 50% or more counts as likely to cancel. A planning guide, not a "
               "forecast. Each reservation is counted once, even if it was saved more than once.")


def history_view():
    """Booking history dataset (and the fallback when no reservation is on the books): the overview as before."""
    # ------------------------------------------------------------------ 1. at a glance: four numbers
    if current is not None:
        hist = analytics.summary(d)
        section("At a glance", f"Expected results of your {current['bookings']:,} predicted reservations")
    elif mode == DATA_CURRENT:
        section("At a glance", "No predicted reservations yet, so the booking history dataset is shown")
    else:
        section("At a glance", f"{last['month']:%B %Y}, the latest month in the booking history dataset")
    k = kpis("ov_glance", ["payments", "event_busy", "money_off", "call"], {1: "coral", 2: "coral", 3: "coral"})
    if current is not None:
        k[0].metric("Expected room revenue", euros(current["room_revenue"]),
                    f"of {euros(current['room_revenue'] + current['revenue_lost'])} booked", **off,
                    help="Room rate × nights of the reservations not flagged as likely to cancel.")
        k[1].metric("Likely to cancel", pct(current["cancel_rate"]),
                    f"{(current['cancel_rate'] - hist['cancel_rate']) * 100:+.1f} pts vs booking history",
                    delta_color="inverse", border=True,
                    help="Share of your predicted reservations flagged as likely to cancel, against the real cancellation "
                         "rate in the booking history.")
    else:
        k[0].metric("Room revenue", euros(last["room_revenue"]),
                    vs(last["room_revenue"], ya is not None and ya["room_revenue"]), border=True)
        k[1].metric("Cancellation rate", pct(last["cancel_rate"]),
                    vs(last["cancel_rate"], ya is not None and ya["cancel_rate"], pts=True), delta_color="inverse",
                    border=True)
    if s is not None:
        scope = "upcoming arrivals" if label.startswith("Arrivals from today") else "latest 4 weeks"
        k[2].metric("Revenue flagged", euros(s["revenue_flagged"]), f"{s['flagged']:,} of {s['bookings']:,} · {scope}",
                    **off, help="Room rate × nights of the saved reservations flagged as likely to cancel. Not a forecast "
                                "of lost revenue.")
        todo = insights.with_follow_ups(insights.contact_list(window), history.follow_ups())
        left_ = int(todo["status"].isin(insights.OPEN).sum())
        k[3].metric("Guests to contact", f"{left_:,}", f"{len(very_high):,} very high risk · {scope}", **off,
                    help="Flagged guests with no result recorded yet, the same list as the Action list.")
    else:
        k[2].metric("Revenue flagged", "—", "no saved predictions yet", **off)
        k[3].metric("Guests to contact", "—", "upload arrivals to see", **off)

    # ------------------------------------------------------------------ 2. trends: revenue and the weeks at risk
    section("Trends", "Last 12 months of revenue, and the arrivals at risk week by week")
    left, right = st.columns(2, gap="medium")
    trend = (analytics.monthly(dc) if current is not None else m).tail(12).reset_index(drop=True)
    with left:
        if len(trend) >= 2:
            trend = trend.assign(rev=to_display(trend["room_revenue"]),
                                 tag=["Latest" if i == len(trend) - 1 else "Earlier" for i in range(len(trend))])
            best = trend.loc[trend["room_revenue"].idxmax()]
            with chart_card("card_ov_rev", "Room revenue, last 12 months",
                            f"<b>{best['month']:%B %Y}</b> was the best month (<b>{money_short(best['room_revenue'])}</b>)."):
                show_chart(base_chart(alt.Chart(trend).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
                    x=alt.X("yearmonth(month):O", title=None,
                            axis=alt.Axis(format="%b", formatType="time", labelAngle=0, labelOverlap="greedy")),
                    y=alt.Y("rev:Q", title=None, axis=alt.Axis(format="~s")),
                    color=alt.Color("tag:N", scale=alt.Scale(domain=["Latest", "Earlier"], range=["#1E40AF", "#93B4EA"]),
                                    legend=None),
                    tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"),
                             alt.Tooltip("rev:Q", title=f"Room revenue ({code})", format=",.0f")]).properties(height=190)))
                nav_link("views/performance_hotel.py", "Open hotel performance", ":material/trending_up:")
    with right:
        w = insights.weekly(window) if window is not None and len(window) else pd.DataFrame()
        if len(w):
            peak = w.loc[w["flagged"].idxmax()]
            with chart_card("card_ov_weeks", "Arrivals at risk by week",
                            f"Week of <b>{peak['week']:%d %b %Y}</b>: <b>{int(peak['flagged'])} of {int(peak['bookings'])}"
                            "</b> arrivals likely to cancel.", "risk"):
                long = pd.concat([w.assign(Prediction="Likely to cancel", count=w["flagged"]),
                                  w.assign(Prediction="Likely to stay", count=w["bookings"] - w["flagged"])])
                show_chart(base_chart(alt.Chart(long).mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
                    x=alt.X("yearmonthdate(week):O", title=None,
                            axis=alt.Axis(format="%d %b", formatType="time", labelAngle=0, labelOverlap="greedy")),
                    y=alt.Y("count:Q", title=None),
                    color=alt.Color("Prediction:N", scale=OUTCOME, legend=alt.Legend(orient="top", title=None)),
                    order=alt.Order("Prediction:N"),
                    tooltip=[alt.Tooltip("week:T", title="Week of", format="%d %b %Y"), "Prediction:N",
                             alt.Tooltip("count:Q", title="Reservations")]).properties(height=190)))
                nav_link("views/insights.py", "Open the risk outlook", ":material/analytics:")
        else:
            with chart_card("card_ov_weeks", "Arrivals at risk by week"):
                st.caption("Upload upcoming arrivals to see the risk week by week.")

    # ------------------------------------------------------------------ 3. act now: who to call, and why
    section("Act now", "Who to contact, and why")
    if label:
        st.caption(label)
    left, right = st.columns([1.6, 1], gap="medium")
    with left.container(key="card_ov_contact", height="stretch"):
        st.html(card_title("Priority contacts"))
        if contact.empty:
            st.caption("No saved reservation in this period is flagged as likely to cancel.")
        else:
            top5 = contact.head(5)
            view, cfg = money_view(pd.DataFrame({
                "Reference": dash(top5["reference"]), "Arrival": top5["arrival"].dt.strftime("%d %b %Y"),
                "Risk": top5["probability"] * 100, "Stay value": top5["stay_value"],
                "Suggested action": top5["action"].map(convert_euro_text)}), ["Stay value"])
            st.dataframe(view, hide_index=True, width="stretch", column_config={
                **cfg, "Risk": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100, width=100),
                "Suggested action": st.column_config.TextColumn(width="large")})
        nav_link("views/actions.py", f"Open the action list ({len(contact):,})", ":material/checklist:")

    with right.container(key="card_ov_alerts", height="stretch"):
        st.html(card_title("Key findings"))
        points = []
        if window is not None and len(window):
            top = insights.reasons(window, top=1)
            if len(top):
                points.append(("risk", "warning",
                               f'<span class="hs-it">Main risk reason: {escape(convert_euro_text(top.iloc[0]["reason"]))}</span>'
                               f'<span class="hs-id">{escape(top.iloc[0]["action"])}</span>'))
        for f in analytics.findings(d)[:3 - len(points)]:
            points.append((f["kind"] if f["kind"] in ("risk", "good") else "info",
                           {"risk": "warning", "good": "thumb_up"}.get(f["kind"], "insights"),
                           f'<span class="hs-it">{escape(f["title"])}</span><span class="hs-id">{escape(f["action"])}'
                           '</span>'))
        st.html('<div class="hs-alerts">' + "".join(
            f'<div class="hs-alert {kind}">{icon(ic)}<span>{text}</span></div>' for kind, ic, text in points) + '</div>')
        nav_link("views/performance_hotel.py", "See all findings", ":material/lightbulb:")


bs = summary.booking_summary(data, h, d, history.follow_ups()) if mode == DATA_CURRENT and data is not None else None
if bs is not None:
    booking_summary_view(bs)
else:
    history_view()
