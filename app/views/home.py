"""Overview – the hotel at a glance. Historical analysis: real past results only. Current prediction: the saved
reservations. Both views have the same three sections (at a glance, trends, what to do). Details live on the linked
pages."""
import sys as _sys, pathlib as _pl  # make app/common.py importable however the page is launched
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))

from html import escape

import altair as alt
import pandas as pd
import streamlit as st

from common import (ALL_MONTHS, ALL_PROPERTIES, ALL_YEARS, history_filters, month_name, prediction_filters,
                    excel_download, week_axis, card_title, data_stamp, DATA_CURRENT, DATA_HISTORY, OUTCOME, base_chart, booking_history, chart_card, convert_euro_text,
                    currency_code, dash, euros, fx_rates, icon, kpis, money, money_short, money_view, nav_link, page_header, pct,
                    saved_predictions, section, show_chart, to_display)
from hotelsight import analytics, history, summary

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
                            help="Historical analysis: the 2015–2017 dataset, with real results. Current prediction: the reservations "
                                 "you checked or uploaded, with the model's predicted results.") or DATA_HISTORY
data_stamp(mode=mode)

# ------------------------------------------------------------------ data and filters
# Every number, chart, table and the Excel report below are worked out from the rows in the filter bar.
h, data = saved_predictions(apply_follow_ups=True)
if mode == DATA_HISTORY:
    d_all = booking_history()
    # first view: the latest month of the dataset, compared with the same month a year earlier
    d, d_h, hotel, year, month = history_filters(d_all, "ov", default_latest=True)
    m_h = analytics.monthly(d_h)                     # every month of the property, so "vs last year" is right
    m = m_h[m_h["month"].isin(d["month"].unique())].reset_index(drop=True)
elif data is not None:
    _, sel, _ = prediction_filters(data, "ov")


def vs(now, before, pts=False):
    if before is None or before != before or before == 0:
        return None
    return f"{(now - before) * 100:+.1f} pts vs last year" if pts else f"{(now - before) / before:+.1%} vs last year"


def booking_summary_view(bs: dict):
    """Current prediction: the saved reservations in the same three sections as the history view (at a glance,
    trends, what to do), with an Excel report. The details are on Expected performance and Guest follow-up."""
    # ------------------------------------------------------------------ 1. at a glance: four numbers
    head_l, head_r = st.columns([3, 1.3], vertical_alignment="bottom")
    with head_l:
        section("At a glance", f"{bs['label']}: {bs['first']:%d %b %Y} – {bs['last']:%d %b %Y}")
    with head_r, st.container(horizontal=True, gap="small", horizontal_alignment="right", key="ov_sum_dl"):
        stamp, code = pd.Timestamp.now().strftime("%Y-%m-%d"), currency_code()
        st.download_button("Excel report", lambda: summary.excel_report(bs, code=code, fx=fx_rates()),  # on click
                           file_name=f"HotelSight_booking_summary_{stamp}_{code}.xlsx", icon=":material/table_view:",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="ov_sum_xlsx",
                           help="A summary sheet first, then the 14-day forecast, arrivals by week, the full call list "
                                "with phone and email, and where the risk is. Amounts are in the currency chosen in "
                                "the sidebar. Every sheet prints on A4.")
    k = kpis("ov_sum_glance", ["payments", "event_busy", "money_off", "call"], {1: "coral", 2: "coral"})
    k[0].metric("Booked room revenue", euros(bs["revenue"]),
                f"{bs['reservations']:,} reservations · {euros(bs['expected_revenue'])} expected", **off,
                help=f"Room rate × nights of every reservation on the books ({bs['nights']:,.0f} room nights). "
                     "Expected is what remains after the likely cancellations, so it rises when a flagged guest "
                     "confirms and falls when a guest cancels.")
    if bs["history_rate"] is not None:
        k[1].metric("Likely to cancel", pct(bs["share_flagged"]),
                    f"{(bs['share_flagged'] - bs['history_rate']) * 100:+.1f} pts vs usual for these months",
                    delta_color="inverse", border=True,
                    help=f"In the booking history, {bs['history_rate']:.1%} of bookings arriving in the same months "
                         "were cancelled.")
    else:
        k[1].metric("Likely to cancel", pct(bs["share_flagged"]), f"{bs['flagged']:,} reservations", **off)
    k[2].metric("Revenue at risk", euros(bs["revenue_flagged"]),
                f"{bs['share_revenue_flagged']:.0%} of booked · {bs['flagged']:,} reservations", **off,
                help="Room rate × nights of the reservations flagged as likely to cancel. Not a forecast of lost revenue.")
    k[3].metric("Guests to contact", f"{bs['to_contact']:,}",
                f"{bs['overdue']:,} overdue · {bs['due_today']:,} due today", **off,
                help=f"Flagged guests with no result recorded yet, the same list as Guest follow-up. Overdue: the "
                     f"contact date (7 days before arrival) has passed. {bs['followed_up']:,} of "
                     f"{bs['flagged_total']:,} flagged guests followed up so far.")
    if note := summary.applied_note(bs["applied"]):
        st.caption(note)

    # ------------------------------------------------------------------ 2. trends: revenue and risk by week
    section("Trends", "Booked room revenue and the share likely to cancel, by arrival week")
    w = bs["weekly"]
    left, right = st.columns(2, gap="medium")
    x = alt.X("yearmonthdate(week):O", title=None,
              axis=week_axis(len(w)))
    with left:
        answer = None
        if len(w):
            top = w.loc[w["revenue"].idxmax()]
            answer = (f"The week of <b>{top['week']:%d %b %Y}</b> has the most revenue booked "
                      f"(<b>{money_short(top['revenue'])}</b>, {money_short(top['revenue_flagged'])} at risk).")
        with chart_card("card_ov_rev", "Booked room revenue by week", answer):
            if len(w):
                long = pd.concat([w.assign(Prediction="Likely to cancel", value=to_display(w["revenue_flagged"])),
                                  w.assign(Prediction="Likely to stay", value=to_display(w["expected_revenue"]))])
                show_chart(base_chart(alt.Chart(long).mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
                    x=x, y=alt.Y("value:Q", title=None, axis=alt.Axis(format="~s")),
                    color=alt.Color("Prediction:N", scale=OUTCOME, legend=alt.Legend(orient="top", title=None)),
                    order=alt.Order("Prediction:N"),
                    tooltip=[alt.Tooltip("week:T", title="Week of", format="%d %b %Y"), "Prediction:N",
                             alt.Tooltip("value:Q", title=f"Room revenue ({code})", format=",.0f")]).properties(height=170)))
            hz = bs["horizons"]
            if len(hz):
                f = hz.iloc[0]
                st.caption(f"{f['When']}: {int(f['Arrivals'])} arrivals, {int(f['Likely to cancel'])} likely to cancel "
                           f"({money_short(f['Revenue at risk (EUR)'])} at risk).")
            nav_link("views/insights.py", "Open expected performance", ":material/analytics:")
    with right:
        answer, shown = None, w
        if len(w):
            big = w[w["bookings"] >= 3]
            big = big if len(big) else w
            worst = big.loc[big["share_flagged"].idxmax()]
            answer = (f"The week of <b>{worst['week']:%d %b %Y}</b> is the riskiest (<b>{worst['share_flagged']:.0%}</b>, "
                      f"{int(worst['flagged'])} of {int(worst['bookings'])} likely to cancel).")
            shown = w.assign(rate=w["share_flagged"] * 100,
                             tag=["Riskiest" if wk == worst["week"] else "Other" for wk in w["week"]])
        with chart_card("card_ov_cancel", "Share likely to cancel by week", answer, "risk"):
            if len(w):
                show_chart(base_chart(alt.Chart(shown).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
                    x=x, y=alt.Y("rate:Q", title=None, scale=alt.Scale(domain=[0, 100]),
                                 axis=alt.Axis(format=".0f", labelExpr="datum.label + '%'")),
                    color=alt.Color("tag:N", scale=alt.Scale(domain=["Riskiest", "Other"], range=["#C2353A", "#F0A8A7"]),
                                    legend=None),
                    tooltip=[alt.Tooltip("week:T", title="Week of", format="%d %b %Y"),
                             alt.Tooltip("bookings:Q", title="Reservations"),
                             alt.Tooltip("flagged:Q", title="Likely to cancel"),
                             alt.Tooltip("rate:Q", title="Share likely to cancel (%)", format=".1f")]).properties(height=170)))
            nav_link("views/insights.py", "See risk by segment", ":material/analytics:")

    # ------------------------------------------------------------------ 3. act now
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
        nav_link("views/actions.py", f"Open guest follow-up ({bs['to_contact']:,} to contact)", ":material/checklist:")
    with right.container(key="card_ov_todo", height="stretch"):
        st.html(card_title("Recommended actions"))
        items = [f'<span class="hs-it">Main reason: {escape(convert_euro_text(r["reason"]))}<small>{int(r["bookings"])} '
                 f'reservations</small></span><span class="hs-id">{escape(r["action"])}</span>'
                 for _, r in bs["reasons"].iterrows()]
        done = bs["followed_up"] / bs["flagged_total"] if bs["flagged_total"] else 0
        items.append(f'<span class="hs-it">Follow-up</span><span class="hs-id">{bs["followed_up"]:,} of '
                     f'{bs["flagged_total"]:,} flagged guests done ({done:.0%}).</span>')
        st.html('<div class="hs-alerts">' + "".join(
            f'<div class="hs-alert info">{icon("task_alt")}<span>{t}</span></div>' for t in items) + "</div>")
    st.caption("Expected results: a reservation at 50% or more counts as likely to cancel. A planning guide, not a "
               "forecast. Each reservation is counted once, even if it was saved more than once.")


def period_label() -> str:
    """The filters in words, e.g. 'August 2017 · City Hotel'."""
    when = (f"{month_name(month)} {year}" if month != ALL_MONTHS and year != ALL_YEARS else
            f"{month_name(month)}, every year" if month != ALL_MONTHS else
            str(year) if year != ALL_YEARS else f"{d['month'].min():%b %Y} – {d['month'].max():%b %Y}")
    return f"{when} · {'Both hotels' if hotel == ALL_PROPERTIES else hotel}"


def history_view():
    """Booking history dataset: the real results of past bookings only, for the rows in the filter bar. Nothing here
    comes from saved predictions, which have their own view (Current prediction)."""
    if d.empty:
        st.warning("There are no bookings for this property and period. Try another month or year.",
                   icon=":material/filter_alt_off:")
        return
    s = analytics.summary(d)
    # the same months a year earlier, for a fair comparison (only when a year is chosen)
    prev = None
    if year != ALL_YEARS:
        months = set(d["arrival"].dt.month.unique())
        p = d_h[(d_h["arrival"].dt.year == year - 1) & d_h["arrival"].dt.month.isin(months)]
        # compare only when the year before has every one of these months (the data start in July 2015), so a
        # full year is never compared with half a year
        prev = analytics.summary(p) if len(p) and set(p["arrival"].dt.month.unique()) == months else None
    before = lambda k: prev[k] if prev else None          # noqa: E731

    # ------------------------------------------------------------------ 1. at a glance: four numbers
    head_l, head_r = st.columns([3, 1.3], vertical_alignment="bottom")
    with head_l:
        section("At a glance", period_label() + (", compared with the same months a year earlier" if prev else
                                                 ", no comparison because the dataset does not have these months a "
                                                 "year earlier" if year != ALL_YEARS else ""))
    with head_r, st.container(horizontal=True, horizontal_alignment="right", key="ov_hist_dl"):
        code = currency_code()
        g = analytics.by_group(d, "segment").sort_values("revenue_lost", ascending=False)
        excel_download("Overview - Historical analysis", {
            "Monthly results": pd.DataFrame({
                "Month": m["month"].dt.strftime("%B %Y"), "Bookings": m["bookings"], "Cancelled": m["cancelled"],
                "Cancellation rate %": m["cancel_rate"] * 100, f"Room revenue ({code})": to_display(m["room_revenue"]),
                "Room nights sold": m["rooms_sold"], f"ADR ({code})": to_display(m["adr"]),
                f"Revenue lost ({code})": to_display(m["revenue_lost"]),
                "Room revenue vs last year %": m["revenue_growth"] * 100}),
            "Revenue lost by booking source": pd.DataFrame({
                "Booking source": g["group"], "Bookings": g["bookings"], "Cancellation rate %": g["cancel_rate"] * 100,
                f"Revenue lost ({code})": to_display(g["revenue_lost"])}),
            "Key findings": pd.DataFrame([{"Finding": f["title"], "Detail": f["finding"], "Suggested action": f["action"]}
                                          for f in analytics.findings(d)])},
            "ov_hist", subtitle=f"{period_label()}, real outcomes", label="Excel report", width="content")
    k = kpis("ov_glance", ["payments", "event_busy", "money_off", "hotel"])
    k[0].metric("Room revenue", euros(s["room_revenue"]), vs(s["room_revenue"], before("room_revenue")), border=True,
                help="Room rate × nights of the bookings that stayed.")
    k[1].metric("Cancellation rate", pct(s["cancel_rate"]), vs(s["cancel_rate"], before("cancel_rate"), pts=True),
                delta_color="inverse", border=True,
                help="Share of the bookings that were cancelled or did not show up.")
    k[2].metric("Revenue lost", euros(s["revenue_lost"]), vs(s["revenue_lost"], before("revenue_lost")),
                delta_color="inverse", border=True,
                help="Room rate × nights of the bookings that were cancelled or did not show up.")
    k[3].metric("Bookings", f"{s['bookings']:,}", vs(s["bookings"], before("bookings")), border=True,
                help="Bookings arriving in the period, kept and cancelled.")

    # ------------------------------------------------------------------ 2. trends: revenue and cancellations
    # one month chosen: the 12 months up to it; otherwise the months in the filters (the last 12 when there are more)
    if len(m) == 1:
        chosen = m["month"].iloc[0]
        trend = m_h[(m_h["month"] > chosen - pd.DateOffset(years=1)) & (m_h["month"] <= chosen)]
        note = f"the 12 months up to {chosen:%B %Y}"
    else:
        trend, chosen = m.tail(12), None
        note = "the last 12 months in the filters" if len(m) > 12 else "the months in the filters"
    trend = trend.reset_index(drop=True)
    pick = chosen if chosen is not None else trend["month"].iloc[-1]
    trend = trend.assign(rev=to_display(trend["room_revenue"]), rate=trend["cancel_rate"] * 100,
                         tag=["Chosen" if mo == pick else "Other" for mo in trend["month"]])
    section("Trends", f"Room revenue and the cancellation rate, {note}")
    left, right = st.columns(2, gap="medium")
    x = alt.X("yearmonth(month):O", title=None, axis=alt.Axis(format="%b %y", formatType="time", labelAngle=0,
                                                              labelOverlap="greedy"))
    with left:
        best = trend.loc[trend["room_revenue"].idxmax()]
        with chart_card("card_ov_rev", "Room revenue by month",
                        f"<b>{best['month']:%B %Y}</b> was the best month (<b>{money_short(best['room_revenue'])}</b>)."):
            show_chart(base_chart(alt.Chart(trend).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
                x=x, y=alt.Y("rev:Q", title=None, axis=alt.Axis(format="~s")),
                color=alt.Color("tag:N", scale=alt.Scale(domain=["Chosen", "Other"], range=["#1E40AF", "#93B4EA"]),
                                legend=None),
                tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"),
                         alt.Tooltip("rev:Q", title=f"Room revenue ({code})", format=",.0f")]).properties(height=170)))
            nav_link("views/performance_hotel.py", "Open actual performance", ":material/trending_up:")
    with right:
        worst = trend.loc[trend["cancel_rate"].idxmax()]
        with chart_card("card_ov_cancel", "Cancellation rate by month",
                        f"<b>{worst['month']:%B %Y}</b> had the highest rate (<b>{pct(worst['cancel_rate'])}</b> of "
                        f"{int(worst['bookings']):,} bookings cancelled).", "risk"):
            show_chart(base_chart(alt.Chart(trend).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
                x=x, y=alt.Y("rate:Q", title=None, axis=alt.Axis(format=".0f", labelExpr="datum.label + '%'")),
                color=alt.Color("tag:N", scale=alt.Scale(domain=["Chosen", "Other"], range=["#C2353A", "#F0A8A7"]),
                                legend=None),
                tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"),
                         alt.Tooltip("bookings:Q", title="Bookings", format=","),
                         alt.Tooltip("cancelled:Q", title="Cancelled", format=","),
                         alt.Tooltip("rate:Q", title="Cancellation rate (%)", format=".1f")]).properties(height=170)))
            nav_link("views/performance_hotel.py", "Open actual performance", ":material/trending_up:")

    # ------------------------------------------------------------------ 3. what the history shows
    section("What the history shows", f"Where revenue was lost, {period_label()}, and what to do about it")
    left, right = st.columns([1.6, 1], gap="medium")
    with left.container(key="card_ov_lost", height="stretch"):
        st.html(card_title("Where revenue was lost"))
        st.caption(f"Cancelled bookings by booking source, {period_label()}.")
        g = g.head(6)
        view = pd.DataFrame({"Booking source": g["group"], "Bookings": g["bookings"], "Cancelled": g["cancel_rate"] * 100,
                             "Revenue lost": g["revenue_lost"].map(lambda v: money(v, 0))})
        st.dataframe(view, hide_index=True, width="stretch", column_config={
            "Booking source": st.column_config.TextColumn(width="medium"),
            "Bookings": st.column_config.NumberColumn(format="localized", width="small"),
            "Cancelled": st.column_config.NumberColumn(format="%.1f%%", width="small")})
        nav_link("views/performance_hotel.py", "See channels and guests", ":material/trending_up:")

    with right.container(key="card_ov_alerts", height="stretch"):
        st.html(card_title("Key findings"))
        points = [(f["kind"] if f["kind"] in ("risk", "good") else "info",
                   {"risk": "warning", "good": "thumb_up"}.get(f["kind"], "insights"),
                   f'<span class="hs-it">{escape(f["title"])}</span><span class="hs-id">{escape(f["action"])}</span>')
                  for f in analytics.findings(d)[:3]]
        st.html('<div class="hs-alerts">' + "".join(
            f'<div class="hs-alert {kind}">{icon(ic)}<span>{text}</span></div>' for kind, ic, text in points) + '</div>')
        nav_link("views/performance_hotel.py", "See all findings", ":material/lightbulb:")


def no_predictions_view():
    """Current prediction with nothing saved yet: say so plainly instead of repeating the history view."""
    with st.container(key="card_ov_empty"):
        st.html(f'<div class="hs-empty">{icon("event_upcoming")}<b>No predicted bookings yet</b>'
                '<span>This view summarises the reservations you check or upload. Upload your upcoming arrivals, or '
                'press Demo: 200 upcoming arrivals on the Upload reservations page, and the summary appears here. '
                'Choose Historical analysis to see the real results of the 2015–2017 dataset.</span></div>')
        with st.container(horizontal=True, gap="small", horizontal_alignment="center"):
            with st.container(width="content"):
                nav_link("views/batch.py", "Upload reservations", ":material/upload_file:")
            with st.container(width="content"):
                nav_link("views/predict.py", "Check a reservation", ":material/event_available:")


if mode == DATA_HISTORY:
    history_view()
elif data is None:
    no_predictions_view()
elif sel.empty:
    st.warning("No saved reservations match these filters.", icon=":material/filter_alt_off:")
else:
    # the usual cancellation rate comes from the booking history for the same arrival months, and for the same
    # property when the reservations in the filters are all at one property that is in the history
    past = booking_history()
    props = sel["hotel"].unique()
    if len(props) == 1 and props[0] in set(past["hotel"]):
        past = past[past["hotel"] == props[0]]
    bs = summary.booking_summary(sel, h, past, history.follow_ups(), as_given=True)
    if bs is None:
        st.info("Every reservation in these filters has been cancelled by the guest, so there is nothing on the "
                "books.", icon=":material/filter_alt_off:")
    else:
        booking_summary_view(bs)
