"""Expected performance – the analysis of the current bookings (the saved predictions). It has the same tabs as
Actual performance, which analyses the past bookings: Key findings, Revenue, Cancellations, Channels and guests, and one tab
of its own, Reasons and actions. Every chart can be clicked to see the reservations behind it."""
import sys as _sys, pathlib as _pl  # make app/common.py importable however the page is launched
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from common import (week_axis, month_axis, night_axis, BAR, ALL_UPLOADS, base_chart, show_chart, ALL_WEEKS, ALL_YEARS, CANCEL, INK, OUTCOME, PICK_HINT, STAY, chart_card,
                    clickable_chart, convert_euro_text, currency_code, dash, data_stamp, details, euros, kpis,
                    money_short, money_view, nav_link, page_header, pct, picked_row, prediction_filters, row_key, saved_predictions,
                    section, numbers_panel, to_display, page_report, page_report_slot, report_rows, findings_rows, month_year_table)
from hotelsight import analytics, insights, summary

BAND_COLOURS = ["#BCD3EE", "#7FA8D8", "#4A7FBF", "#1F4E8C"]     # one hue: the higher the risk, the darker
off = {"delta_color": "off", "delta_arrow": "off", "border": True}
ss = st.session_state

page_header("Current prediction", "Expected performance",
            "Your checked and uploaded reservations: which are likely to cancel, when, where, why and what it means for "
            "revenue. Click any chart for the reservations behind it.")
data_stamp(current_only=True)

h, data = saved_predictions(apply_follow_ups=True)
if data is None:
    st.info("No saved predictions yet. Check a reservation or upload a file first, and the outlook appears here.",
            icon=":material/analytics:")
    st.stop()
applied = summary.applied_note(summary.applied_results(insights.unique_reservations(data)))
data = data[~data["released"]]           # guests who said they will cancel are off the books
if data.empty:
    st.info("Every saved reservation has been cancelled by the guest, so there is nothing on the books.",
            icon=":material/analytics:")
    st.stop()

d, sel, week = prediction_filters(data, "ins")
if applied:
    st.caption(applied)
if sel.empty:
    st.warning("No saved predictions match these filters.", icon=":material/filter_alt_off:")
    st.stop()
code = currency_code()


def reservations(rows: pd.DataFrame, key: str):
    """The reservations behind a clicked chart: a short summary, the main reasons, the full list and a download."""
    s = insights.summary(rows)
    m = kpis(f"drill_{key}", ["luggage", "event_busy", "payments", "how_to_reg"], {1: "coral", 2: "coral"})
    m[0].metric("Reservations", f"{s['bookings']:,}", f"{int(s['nights_flagged']):,} room nights at risk", **off)
    m[1].metric("Likely to cancel", f"{s['flagged']:,}", pct(s["share_flagged"]) + " of them", **off)
    m[2].metric("Revenue flagged", euros(s["revenue_flagged"]), f"of {euros(s['revenue'])} booked", **off)
    m[3].metric("Expected arrivals", f"{s['expected_arrivals']:,}", "not flagged", **off)
    top = insights.reasons(rows, top=3)
    if len(top):
        st.caption("Main reasons here: " + "; ".join(f"{convert_euro_text(r['reason'])} ({int(r['bookings'])})"
                                                      for _, r in top.iterrows()) + ".")
    r = rows.sort_values(["flagged", "probability"], ascending=False)
    flagged = r["flagged"] == 1
    table = pd.DataFrame({
        "Reference": dash(r["reference"]), "Arrival": r["arrival"].dt.strftime("%d %b %Y"),
        "Risk": r["probability"] * 100,
        "Prediction": np.where(flagged, "Likely to cancel", "Likely to stay"),
        "Main reason": np.where(flagged, r["reason"].map(convert_euro_text), "—"),
        "Suggested action": np.where(flagged, r["reason"].map(insights.suggested_action), "—"),
        "Stay value (EUR)": r["stay_value"], "Booking source": r["market_segment"], "Deposit": r["deposit_type"],
        "Lead time (days)": r["lead_time"], "Country": r["country"], "Property": r["hotel"]})
    view, cfg = money_view(table, ["Stay value (EUR)"])
    st.dataframe(view, hide_index=True, width="stretch", height=min(38 + 35 * len(view), 380), column_config={
        **cfg, "Risk": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100, width=100),
        "Suggested action": st.column_config.TextColumn(width="large")})
    st.download_button("Download these reservations (CSV)", table.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"HotelSight_{key}_reservations.csv", mime="text/csv", icon=":material/download:",
                       key=f"dl_drill_{key}")


def open_week_in_action_list(when: pd.Timestamp):
    """Open guest follow-up on the same upload and arrival week."""
    pick = ss.get("ins_batch", ALL_UPLOADS)
    ss["act_batch"] = pick
    ss[f"act_year_{pick}"] = ALL_YEARS
    ss[f"act_week_{pick}_{ALL_YEARS}"] = when
    st.switch_page("views/actions.py")


prev = None
if week != ALL_WEEKS:
    before = d[d["week"] == week - pd.Timedelta(days=7)]
    prev = insights.summary(before) if len(before) else None

# ------------------------------------------------------------------ headline figures
s = insights.summary(sel)
head_l, head_r = st.columns([3, 1.3], vertical_alignment="bottom")
with head_l:
    section("This selection" if week == ALL_WEEKS else f"Week of {week:%d %b %Y}",
            "Compared with the previous week" if prev else "Saved predictions in the filters above")
with head_r:
    report_slot = page_report_slot()          # the Excel report button, filled in at the end of the page
k = kpis("ins", ["luggage", "event_busy", "payments", "how_to_reg", "bed"], {1: "coral", 2: "coral", 4: "coral"})
if prev:
    k[0].metric("Arrivals", f"{s['bookings']:,}", f"{s['bookings'] - prev['bookings']:+,} vs previous week",
                delta_color="off", border=True)
    k[1].metric("Likely to cancel", pct(s["share_flagged"]),
                f"{(s['share_flagged'] - prev['share_flagged']) * 100:+.1f} pts vs previous week",
                delta_color="inverse", border=True)
    diff = s["revenue_flagged"] - prev["revenue_flagged"]
    k[2].metric("Revenue flagged", euros(s["revenue_flagged"]),
                f"{'+' if diff >= 0 else '-'}{euros(abs(diff))} vs previous week", delta_color="inverse", border=True,
                help="Room rate × nights of the reservations flagged as likely to cancel. Not a forecast of lost "
                     "revenue.")
else:
    k[0].metric("Arrivals", f"{s['bookings']:,}", "saved reservations", **off)
    k[1].metric("Likely to cancel", pct(s["share_flagged"]), f"{s['flagged']:,} reservations", **off)
    k[2].metric("Revenue flagged", euros(s["revenue_flagged"]), f"of {euros(s['revenue'])} booked", **off,
                help="Room rate × nights of the reservations flagged as likely to cancel. Not a forecast of lost "
                     "revenue.")
k[3].metric("Expected arrivals", f"{s['expected_arrivals']:,}", "booked minus likely to cancel", **off,
            help="Reservations not flagged as likely to cancel. A planning guide, not a guarantee.")
k[4].metric("Room nights at risk", f"{int(s['nights_flagged']):,}", "nights of flagged reservations", **off)


# ------------------------------------------------------------------ the tabs, the same as on Actual performance
tab_find, tab_rev, tab_can, tab_mix, tab_act = st.tabs(
    ["Key findings", "Revenue", "Cancellations", "Channels and guests", "Reasons and actions"])


def axis_for(grain, months=12):
    """`months` is the number of bands on the chart: months for the month view, weeks for the week view."""
    if grain == "Month":
        return (alt.X("yearmonth(week):O", title=None, scale=alt.Scale(paddingOuter=1),
                      axis=month_axis(months)),
                alt.Tooltip("week:T", title="Month", format="%B %Y"))
    return (alt.X("yearmonthdate(week):O", title="Week of arrival", scale=alt.Scale(paddingOuter=1),
                  axis=week_axis(months)),
            alt.Tooltip("week:T", title="Week of", format="%d %b %Y"))


def over_time(prefix, card, title, views):
    """A chart of the arrivals by week or month, with a view switch, an arrival-year filter and click-through."""
    years = ["All years"] + [str(y) for y in sorted(int(y) for y in d["arrival"].dt.year.dropna().unique())]
    year_key, grain_key, view_key = f"{prefix}_chart_year", f"{prefix}_grain", f"{prefix}_view"
    if ss.get(year_key) not in years:
        ss.pop(year_key, None)
    chart_year = ss.get(year_key) or "All years"
    dy = d if chart_year == "All years" else d[d["arrival"].dt.year == int(chart_year)]   # rows on this chart
    grain = ss.get(grain_key) or "Week"
    w = insights.monthly(dy) if grain == "Month" else insights.weekly(dy)
    w["key"] = w["week"].dt.strftime("%Y-%m-%d")
    view_now = ss.get(view_key) or views[0]          # the summary line follows the chosen view
    answer = None
    if len(w):
        def when(row):
            return f"{row['week']:%B %Y}" if grain == "Month" else f"the week of {row['week']:%d %b %Y}"
        if view_now == "Share likely to cancel":
            big = w[w["bookings"] >= 5]   # ignore tiny periods, where one booking swings the share
            peak = (big if len(big) else w).sort_values(["share_flagged", "bookings"], ascending=False).iloc[0]
            answer = (f"The highest share likely to cancel is in <b>{when(peak)}</b>: <b>{peak['share_flagged']:.0%}</b> "
                      f"({int(peak['flagged'])} of {int(peak['bookings'])} reservations)"
                      + (", counting periods with at least 5 arrivals." if len(big) else "."))
        else:
            peak = w.loc[w["flagged"].idxmax()]
            answer = (f"The most arrivals likely to cancel fall in <b>{when(peak)}</b>: <b>{int(peak['flagged'])} of "
                      f"{int(peak['bookings'])}</b> reservations ({money_short(peak['revenue_flagged'])} at risk).")
    with chart_card(card, title, answer, "risk"):
        c1, c2, c3 = st.columns([2.2, 1, 0.9], vertical_alignment="center")
        view = c1.segmented_control("Show", views, default=views[0], key=view_key, label_visibility="collapsed")
        c2.selectbox("Arrival year", years, key=year_key, label_visibility="collapsed",
                     help="Show one arrival year on this chart, or all of them.")
        c3.segmented_control("Period", ["Week", "Month"], default="Week", key=grain_key, label_visibility="collapsed")
        x, tip = axis_for(grain, len(w))
        if view == "Share likely to cancel":
            chart = alt.Chart(w).mark_line(point={"size": 70, "filled": True}, color=BAR, strokeWidth=2.5).encode(
                x=x, y=alt.Y("share_flagged:Q", title="Likely to cancel", axis=alt.Axis(format="%")),
                tooltip=[tip, alt.Tooltip("bookings:Q", title="Arrivals"),
                         alt.Tooltip("flagged:Q", title="Likely to cancel"),
                         alt.Tooltip("share_flagged:Q", title="Share likely to cancel", format=".1%")])
        else:
            long = pd.concat([w.assign(Prediction="Likely to cancel", count=w["flagged"]),
                              w.assign(Prediction="Likely to stay", count=w["bookings"] - w["flagged"])])
            chart = alt.Chart(long).mark_bar().encode(
                x=x, y=alt.Y("count:Q", title="Arrivals"),
                color=alt.Color("Prediction:N", scale=OUTCOME, legend=alt.Legend(orient="top", title=None)),
                order=alt.Order("Prediction:N"),
                tooltip=[tip, "Prediction:N", alt.Tooltip("count:Q", title="Reservations")])
        extra = []
        if week != ALL_WEEKS and grain != "Month":
            extra.append(alt.Chart(pd.DataFrame({"week": [week]})).mark_rule(
                color=INK, strokeDash=[4, 3], strokeWidth=1.5).encode(x="yearmonthdate(week):O"))
        picked_period = clickable_chart(chart, "key", f"{prefix}_weeks_{grain}_{view}", extra, height=200)
        st.caption(PICK_HINT + (" Dashed line: the week chosen in the filters." if extra else ""))

    if picked_period:
        start = pd.Timestamp(picked_period)
        if grain == "Month":
            rows, label = dy[dy["arrival"].dt.to_period("M").dt.to_timestamp() == start], f"Arrivals in {start:%B %Y}"
        else:
            rows, label = dy[dy["week"] == start], f"Arrivals in the week of {start:%d %b %Y}"
        def body():
            reservations(rows, "period")
            if grain == "Week" and st.button("Open this week in guest follow-up", icon=":material/checklist:",
                                             key=f"{prefix}_open_week"):
                open_week_in_action_list(start)
        details(label, "Every saved reservation arriving in this period, riskiest first.", body)


def open_group(by, col, b, picked):
    keys = sel[col].astype(str)
    rows = sel[~keys.isin(b["group"])] if picked == "Other" else sel[keys == picked]
    details(f"{by.replace(' (top 10)', '')}: {picked}", "Every saved reservation in this group, riskiest first.",
            lambda: reservations(rows, "group"))


def expected_view(rows: pd.DataFrame) -> pd.DataFrame:
    """The reservations as expected results (flagged = expected cancellation), in the shape Actual performance uses."""
    return analytics.from_predictions(h.loc[rows.index])


# ------------------------------------------------------------------ key findings
FIND_TONE = {"risk": "hs-find risk", "good": "hs-find good", "info": "hs-find"}


@st.fragment
def findings_tab():
    st.caption("What your current bookings in the filters above say, in plain words, with a suggested action for each. "
               "These are patterns in the predictions, not proven causes, and they change as you add predictions.")
    found = analytics.findings(expected_view(sel), expected=True)
    if not found:
        st.caption("Not enough reservations in this selection for findings yet.")
        return
    cols = st.columns(2, gap="medium")
    for i, item in enumerate(found):
        with cols[i % 2].container(key=f"card_ins_find_{i}"):
            st.html(f'<div class="{FIND_TONE[item["kind"]]}"><div class="hs-card-title">{item["title"]}</div>'
                    f'<p>{convert_euro_text(item["finding"])}</p><div class="hs-act"><span class="hs-label">'
                    f'Suggested action</span>{item["action"]}</div></div>')


with tab_find:
    findings_tab()


# ------------------------------------------------------------------ cards shared by the tabs
def pick_once(*picks):
    """The first card in a row that was clicked: (opener, value) or None."""
    return next((p for p in picks if p and p[1]), None)


def rate_card(card, title, col, label, top=None, order=None):
    """Share likely to cancel for each group of one input, as bars you can click. Returns (opener, picked)."""
    b = insights.breakdown(sel, col, top=top)
    if order:
        b = insights.in_order(b, order)
    with chart_card(card, title, None if b.empty else rate_answer(b), "risk"):
        if b.empty:
            st.caption("No reservations in this selection.")
            return None
        b = b.assign(revenue=to_display(b["revenue_flagged"]))
        bars = alt.Chart(b).mark_bar(color=BAR, cornerRadiusEnd=3, height={"band": 0.6}).encode(
            y=alt.Y("group:N", sort=list(b["group"]), title=None),
            x=alt.X("share_flagged:Q", title="Likely to cancel", axis=alt.Axis(format="%", tickCount=5),
                    scale=alt.Scale(domain=[0, 1])),
            tooltip=[alt.Tooltip("group:N", title=label), alt.Tooltip("bookings:Q", title="Reservations"),
                     alt.Tooltip("flagged:Q", title="Likely to cancel"),
                     alt.Tooltip("share_flagged:Q", title="Share likely to cancel", format=".1%"),
                     alt.Tooltip("revenue:Q", title=f"Revenue at risk ({code})", format=",.0f")])
        labels = bars.mark_text(align="left", dx=4, color=INK, fontSize=12.5, fontWeight=600).encode(
            text=alt.Text("share_flagged:Q", format=".0%"))
        picked = clickable_chart(bars, "group", f"pick_{card}", [labels], height=max(110, 34 * len(b)))
        st.caption(PICK_HINT)
    return (lambda v: open_group(label, col, b, v)), picked


def rate_answer(b):
    big = b[b["bookings"] >= max(3, 0.05 * len(sel))]
    big = big if len(big) >= 2 else b
    hi, lo = big.loc[big["share_flagged"].idxmax()], big.loc[big["share_flagged"].idxmin()]
    if hi["group"] == lo["group"]:
        return (f"<b>{hi['group']}</b>: <b>{hi['share_flagged']:.0%}</b> likely to cancel "
                f"({int(hi['flagged'])} of {int(hi['bookings'])}).")
    return (f"<b>{hi['group']}</b> is the riskiest (<b>{hi['share_flagged']:.0%}</b> likely to cancel, "
            f"{int(hi['flagged'])} of {int(hi['bookings'])}), <b>{lo['group']}</b> the most reliable "
            f"({lo['share_flagged']:.0%}).")


def count_card(card, title, col, label, top=None, order=None):
    """How many reservations each group brings, split into likely to cancel and likely to stay. Click to open."""
    b = insights.breakdown(sel, col, top=top)
    b = insights.in_order(b, order) if order else b.sort_values("bookings", ascending=False).reset_index(drop=True)
    if top is not None and "Other" in set(b["group"]):           # keep 'Other' last
        b = pd.concat([b[b["group"] != "Other"], b[b["group"] == "Other"]], ignore_index=True)
    first = b.loc[b["bookings"].idxmax()] if len(b) else None
    answer = (f"<b>{first['group']}</b> brings the most reservations: <b>{int(first['bookings'])} of {len(sel)}</b> "
              f"({first['bookings'] / max(len(sel), 1):.0%})." if first is not None else None)
    with chart_card(card, title, answer):
        if b.empty:
            st.caption("No reservations in this selection.")
            return None
        long = pd.concat([b.assign(Prediction="Likely to cancel", count=b["flagged"]),
                          b.assign(Prediction="Likely to stay", count=b["bookings"] - b["flagged"])])
        long["share"] = long["bookings"] / max(len(sel), 1)
        bars = alt.Chart(long).mark_bar(height={"band": 0.6}).encode(
            y=alt.Y("group:N", sort=list(b["group"]), title=None),
            x=alt.X("count:Q", title="Reservations"),
            color=alt.Color("Prediction:N", scale=OUTCOME, legend=alt.Legend(orient="top", title=None)),
            order=alt.Order("Prediction:N"),
            tooltip=[alt.Tooltip("group:N", title=label), alt.Tooltip("bookings:Q", title="Reservations"),
                     alt.Tooltip("share:Q", title="Share of all reservations", format=".0%"),
                     "Prediction:N", alt.Tooltip("count:Q", title="Of these")])
        picked = clickable_chart(bars, "group", f"pick_{card}", height=max(150, 30 * len(b) + 60))
        st.caption(PICK_HINT)
    return (lambda v: open_group(label, col, b, v)), picked


# ------------------------------------------------------------------ revenue
@st.fragment
def revenue_tab():
    m = insights.monthly(d)
    m["key"] = m["week"].dt.strftime("%Y-%m-%d")
    left, right = st.columns(2, gap="medium")
    rev_pick = None
    with left:
        answer = None
        if len(m):
            best = m.loc[m["revenue"].idxmax()]
            answer = (f"<b>{best['week']:%B %Y}</b> has the most room revenue booked (<b>{money_short(best['revenue'])}</b>), "
                      f"of which {money_short(best['revenue_flagged'])} is from reservations likely to cancel.")
        with chart_card("card_ins_rev", "Booked room revenue by month", answer, "risk"):
            mm = m.assign(stay_d=to_display(m["expected_revenue"]), flag_d=to_display(m["revenue_flagged"]),
                          all_d=to_display(m["revenue"]))
            long = pd.concat([mm.assign(Prediction="Likely to cancel", value=mm["flag_d"]),
                              mm.assign(Prediction="Likely to stay", value=mm["stay_d"])])
            chart = alt.Chart(long).mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2).encode(
                x=alt.X("yearmonth(week):O", title=None,
                        axis=month_axis(len(m))),
                y=alt.Y("value:Q", title=f"Room revenue ({code})", axis=alt.Axis(format="~s")),
                color=alt.Color("Prediction:N", scale=OUTCOME, legend=alt.Legend(orient="top", title=None)),
                order=alt.Order("Prediction:N"),
                tooltip=[alt.Tooltip("week:T", title="Month", format="%B %Y"),
                         alt.Tooltip("all_d:Q", title=f"Booked ({code})", format=",.0f"),
                         alt.Tooltip("stay_d:Q", title=f"Expected, likely stays ({code})", format=",.0f"),
                         alt.Tooltip("flag_d:Q", title=f"At risk, likely to cancel ({code})", format=",.0f"),
                         alt.Tooltip("bookings:Q", title="Reservations")])
            rev_pick = clickable_chart(chart, "key", "ins_rev_month", height=190)
            st.caption("Room rate × nights, by arrival month. Blue is expected to be earned, red is at risk. "
                       + PICK_HINT)
    with right:
        a = m.dropna(subset=["expected_adr"])
        answer = None
        if len(a):
            hi, lo = a.loc[a["expected_adr"].idxmax()], a.loc[a["expected_adr"].idxmin()]
            answer = (f"Rooms are dearest in <b>{hi['week']:%B %Y}</b> (<b>{euros(hi['expected_adr'])}</b> a night) and "
                      f"cheapest in <b>{lo['week']:%B %Y}</b> ({euros(lo['expected_adr'])}).")
        with chart_card("card_ins_adr", "Expected average daily rate by month", answer):
            show_chart(base_chart(alt.Chart(a.assign(adr_d=to_display(a["expected_adr"]))).mark_line(
                point={"size": 70, "filled": True}, color=STAY, strokeWidth=2.5).encode(
                x=alt.X("yearmonth(week):O", title=None,
                        axis=month_axis(len(a))),
                y=alt.Y("adr_d:Q", title=f"Expected ADR ({code})"),
                tooltip=[alt.Tooltip("week:T", title="Month", format="%B %Y"),
                         alt.Tooltip("adr_d:Q", title=f"Expected ADR ({code})", format=",.2f"),
                         alt.Tooltip("expected_arrivals:Q", title="Reservations likely to stay")]).properties(height=190)))
            st.caption("Average daily rate (ADR) of the reservations likely to stay: room revenue divided by room nights.")

    with st.expander("More detail: busiest nights and length of stay", icon=":material/expand_more:"):
        n = analytics.rooms_sold_by_night(expected_view(d))
        n = n.groupby("night", as_index=False)["rooms"].sum()
        if len(n):
            peak = n.loc[n["rooms"].idxmax()]
            with chart_card("card_ins_nights", "Rooms expected per night",
                            f"The busiest night is <b>{peak['night']:%A %d %B %Y}</b> with <b>{int(peak['rooms'])} "
                            "rooms</b> expected. Plan staff and prices for nights like this."):
                show_chart(base_chart(alt.Chart(n).mark_area(color=STAY, opacity=.3, line={"color": STAY}).encode(
                    x=alt.X("night:T", title=None, axis=night_axis(len(n))),
                    y=alt.Y("rooms:Q", title="Rooms expected"),
                    tooltip=[alt.Tooltip("night:T", title="Night", format="%a %d %b %Y"),
                             alt.Tooltip("rooms:Q", title="Rooms expected")]).properties(height=200)))
                st.caption("Rooms of the reservations likely to stay, night by night.")
        stay = count_card("card_ins_stay", "Length of stay", "stay_band", "Length of stay", order=insights.STAY_LABELS)
    if rev_pick:
        start = pd.Timestamp(rev_pick)
        rows = d[d["arrival"].dt.to_period("M").dt.to_timestamp() == start]
        details(f"Arrivals in {start:%B %Y}", "Every saved reservation arriving in this month, riskiest first.",
                lambda: reservations(rows, "rev_month"))
    elif (p := pick_once(stay)):
        p[0](p[1])


with tab_rev:
    revenue_tab()


# ------------------------------------------------------------------ cancellations
@st.fragment
def cancellations_tab():
    over_time("ins", "card_ins_weeks", "Arrivals and cancellation risk over time",
              ["Arrivals", "Share likely to cancel"])
    left, right = st.columns(2, gap="medium")
    with left:
        s2 = sel.assign(when=insights.time_to_arrival(sel))
        t = insights.in_order(insights.breakdown(s2, "when"), insights.ARRIVAL_LABELS)
        soon = t[(t["group"] != "Already arrived") & (t["flagged"] > 0)]
        answer = None
        if len(soon):
            f = soon.iloc[0]
            when = {"Next 7 days": "in the next 7 days", "Later": "later than 90 days from now"}.get(
                f["group"], f"in {f['group']}")
            answer = (f"<b>{int(f['flagged'])} of {int(f['bookings'])}</b> reservations arriving {when} are likely to "
                      f"cancel (<b>{money_short(f['revenue_flagged'])}</b> at risk). Contact these first.")
        with chart_card("card_ins_timing", "Risk by time to arrival", answer, "risk"):
            t = t.assign(revenue=to_display(t["revenue_flagged"]))
            bars = alt.Chart(t).mark_bar(color=CANCEL, cornerRadiusEnd=3, height={"band": .6}).encode(
                y=alt.Y("group:N", sort=insights.ARRIVAL_LABELS, title="Arriving"),
                x=alt.X("share_flagged:Q", title="Share likely to cancel", axis=alt.Axis(format="%"),
                        scale=alt.Scale(domain=[0, 1])),
                tooltip=[alt.Tooltip("group:N", title="Arriving"), alt.Tooltip("bookings:Q", title="Reservations"),
                         alt.Tooltip("flagged:Q", title="Likely to cancel"),
                         alt.Tooltip("revenue:Q", title=f"Revenue at risk ({code})", format=",.0f")])
            labels = bars.mark_text(align="left", dx=4, color=INK, fontSize=12.5, fontWeight=600).encode(
                text=alt.Text("share_flagged:Q", format=".0%"))
            when_pick = clickable_chart(bars, "group", "ins_timing", [labels], height=max(120, 36 * len(t)))
            st.caption("Counted from today. " + PICK_HINT)
    with right:
        bd = insights.bands(sel)
        vh = bd[bd["band"] == insights.BAND_LABELS[-1]].iloc[0]
        with chart_card("card_ins_bands", "Reservations by risk band",
                        f"<b>{int(vh['bookings']):,} reservations</b> are very high risk ({money_short(vh['revenue'])} "
                        "booked). Contact these first.", "risk"):
            bd = bd.assign(revenue_display=to_display(bd["revenue"]))
            bars = alt.Chart(bd).mark_bar(cornerRadiusEnd=3, height={"band": 0.6}).encode(
                y=alt.Y("band:N", sort=insights.BAND_LABELS, title=None),
                x=alt.X("bookings:Q", title="Reservations",           # room on the right for the number labels
                        scale=alt.Scale(domain=[0, max(1, int(bd["bookings"].max())) * 1.15], nice=False)),
                color=alt.Color("band:N", scale=alt.Scale(domain=insights.BAND_LABELS, range=BAND_COLOURS), legend=None),
                tooltip=[alt.Tooltip("band:N", title="Risk"), alt.Tooltip("bookings:Q", title="Reservations"),
                         alt.Tooltip("revenue_display:Q", title=f"Booked revenue ({code})", format=",.0f")])
            labels = alt.Chart(bd).mark_text(align="left", dx=4, color=INK, fontSize=12.5, fontWeight=600).encode(
                y=alt.Y("band:N", sort=insights.BAND_LABELS), x="bookings:Q", text=alt.Text("bookings:Q", format=","))
            band_pick = clickable_chart(bars, "band", "ins_bands", [labels], height=170)
            st.caption("Risk bands by cancellation probability. From 50% a reservation counts as likely to cancel. "
                       + PICK_HINT)
            nav_link("views/actions.py", "Open guest follow-up", ":material/checklist:")
    left, right = st.columns(2, gap="medium")
    with left:
        lead = rate_card("card_ins_lead", "Risk by booking lead time", "lead_band", "Lead time",
                         order=insights.LEAD_LABELS)
    with right:
        dep = rate_card("card_ins_deposit", "Risk by deposit type", "deposit_type", "Deposit type")
    if when_pick:
        details(f"Arriving: {when_pick}", "Every saved reservation in this group, riskiest first.",
                lambda: reservations(s2[s2["when"] == when_pick], "timing"))
    elif band_pick:
        details(f"Risk band: {band_pick}", "Every saved reservation in this band, riskiest first.",
                lambda: reservations(sel[sel["risk_band"].astype(str) == band_pick], "band"))
    elif (p := pick_once(lead, dep)):
        p[0](p[1])


with tab_can:
    cancellations_tab()


# ------------------------------------------------------------------ channels and guests
def channel_table():
    """Every booking source in the selection with its reservations, risk and money, as exact numbers."""
    b = insights.breakdown(sel, "market_segment")
    if b.empty:
        return
    g = sel.groupby("market_segment", observed=True)["stay_value"].sum()
    b = b.assign(booked=b["group"].map(g).fillna(0.0)).sort_values("bookings", ascending=False)
    top = b.loc[b["revenue_flagged"].idxmax()]
    with chart_card("card_ins_chan_table", "Channel risk",
                    f"<b>{top['group']}</b> has the most revenue at risk (<b>{money_short(top['revenue_flagged'])}"
                    f"</b> of {money_short(top['booked'])} booked)." if top["revenue_flagged"] else None, "risk"):
        st.dataframe(pd.DataFrame({
            "Channel": b["group"], "Reservations": b["bookings"],
            "Share of reservations": b["bookings"] / max(len(sel), 1) * 100,
            "Likely to cancel": b["share_flagged"] * 100,
            f"Booked revenue ({code})": to_display(b["booked"]).round(0),
            f"Revenue at risk ({code})": to_display(b["revenue_flagged"]).round(0)}),
            hide_index=True, width="stretch", column_config={
                "Share of reservations": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100),
                "Likely to cancel": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100),
                f"Booked revenue ({code})": st.column_config.NumberColumn(format="localized"),
                f"Revenue at risk ({code})": st.column_config.NumberColumn(format="localized")})
        st.caption("Every booking source in the filters. Booked revenue is room rate × nights. Revenue at risk is "
                   "the booked revenue of the reservations likely to cancel.")


@st.fragment
def mix_tab():
    row1 = st.columns(2, gap="medium")
    with row1[0]:
        mix = count_card("card_ins_mix", "Booking mix by channel", "market_segment", "Booking source")
    with row1[1]:
        chan = rate_card("card_ins_chan", "Risk by channel", "market_segment", "Booking source")
    channel_table()
    row2 = st.columns(2, gap="medium")
    with row2[0]:
        ctry = count_card("card_ins_country", "Bookings by guest country", "country", "Guest country", top=10)
    with row2[1]:
        guest = rate_card("card_ins_guest", "Returning vs first-time guests", "guest", "Guest")
    row3 = st.columns(2, gap="medium")
    with row3[0]:
        cust = rate_card("card_ins_cust", "Risk by customer type", "customer_type", "Customer type")
    with row3[1]:
        hotel = rate_card("card_ins_hotel", "Risk by hotel", "hotel", "Hotel")
    if (p := pick_once(mix, chan, ctry, guest, cust, hotel)):
        p[0](p[1])


with tab_mix:
    mix_tab()


# ------------------------------------------------------------------ reasons and actions (only here: needs live reservations)
@st.fragment
def reasons_tab():
    r = insights.reasons(sel)
    if r.empty:
        with chart_card("card_ins_reasons", "Main risk reasons and recommended actions"):
            st.caption("No reservation in this selection is flagged as likely to cancel.")
        return
    top_r = r.iloc[0]
    with chart_card("card_ins_reasons", "Main risk reasons and recommended actions",
                    f"The most common reason is <b>{convert_euro_text(top_r['reason'])}</b> "
                    f"({top_r['share_of_flagged']:.0%} of flagged reservations). Suggested: {top_r['action']}"):
        rv = pd.DataFrame({"Main reason": r["reason"].map(convert_euro_text), "Suggested action": r["action"],
                           "Reservations": r["bookings"], "Share of flagged": r["share_of_flagged"] * 100})
        event = st.dataframe(rv, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                             key=row_key("ins_reason_table"), column_config={
                                 "Share of flagged": st.column_config.ProgressColumn(
                                     format="%.0f%%", min_value=0, max_value=100, width="small"),
                                 "Main reason": st.column_config.TextColumn(width="medium"),
                                 "Suggested action": st.column_config.TextColumn(width="large"),
                                 "Reservations": st.column_config.NumberColumn(width="small")})
        st.caption("The main reason is the detail that raised each reservation's risk most. It is a pattern from past "
                   "bookings, not a proven cause, so the actions are suggestions. Click a row to open its "
                   "reservations.")
        nav_link("views/actions.py", "Open guest follow-up to contact these guests", ":material/checklist:")
    chosen = picked_row(event, "ins_reason_table")
    if chosen is not None:
        reason = r.iloc[chosen]["reason"]
        f = sel[(sel["flagged"] == 1) & (sel["reason"] != "")]
        details(f"Main reason: {convert_euro_text(reason)}", f"Suggested action: {r.iloc[chosen]['action']}",
                lambda: reservations(f[insights.reason_key(f) == reason], "reason"))


with tab_act:
    reasons_tab()

# ------------------------------------------------------------------ every number on the page, one table at a time
def in_year(rows, year):
    return rows if year is None else rows[rows["arrival"].dt.year == year]


def periods(monthly):
    def build(year):
        x = (insights.monthly if monthly else insights.weekly)(in_year(d, year))
        if x.empty:
            return pd.DataFrame()
        rows = in_year(d, year)
        stay = rows[rows["flagged"] == 0]
        adr_total = stay["stay_value"].sum() / stay["nights"].sum() if stay["nights"].sum() > 0 else float("nan")
        t = pd.DataFrame({
            "Month" if monthly else "Week of": x["week"].dt.strftime("%B %Y" if monthly else "%d %b %Y"),
            "Arrivals": x["bookings"], "Likely to cancel": x["flagged"], "Likely to cancel %": x["share_flagged"] * 100,
            "Expected arrivals": x["expected_arrivals"], f"Booked revenue ({code})": to_display(x["revenue"]),
            f"Revenue flagged ({code})": to_display(x["revenue_flagged"]),
            f"Expected revenue ({code})": to_display(x["expected_revenue"]),
            f"Expected ADR ({code})": to_display(x["expected_adr"]),
            # hidden in Excel: the room nights behind the expected ADR, so a filtered Total ADR is right
            "_Expected room nights": (x["expected_revenue"] / x["expected_adr"]).fillna(0.0)})
        total = pd.DataFrame([{t.columns[0]: "Total", "Arrivals": x["bookings"].sum(),
                               "Likely to cancel": x["flagged"].sum(),
                               "Likely to cancel %": x["flagged"].sum() / x["bookings"].sum() * 100,
                               "Expected arrivals": x["expected_arrivals"].sum(),
                               f"Booked revenue ({code})": to_display(x["revenue"].sum()),
                               f"Revenue flagged ({code})": to_display(x["revenue_flagged"].sum()),
                               f"Expected revenue ({code})": to_display(x["expected_revenue"].sum()),
                               f"Expected ADR ({code})": to_display(adr_total),
                               "_Expected room nights": float(t["_Expected room nights"].sum())}])
        return pd.concat([t, total], ignore_index=True)
    return build


def by_group(by):
    return lambda year: group_table(by, year)


def group_table(by, year):
    col = insights.BREAKDOWNS[by]
    x = insights.breakdown(in_year(sel, year), col, top=10 if col == "country" else None)
    return pd.DataFrame() if x.empty else pd.DataFrame({
        by.replace(" (top 10)", ""): x["group"], "Reservations": x["bookings"], "Likely to cancel": x["flagged"],
        "Likely to cancel %": x["share_flagged"] * 100, f"Revenue flagged ({code})": to_display(x["revenue_flagged"])})


def by_band(year):
    x = insights.bands(in_year(sel, year))
    return pd.DataFrame({"Risk band": x["band"], "Reservations": x["bookings"],
                         "Share of reservations %": x["bookings"] / max(x["bookings"].sum(), 1) * 100,
                         f"Booked revenue ({code})": to_display(x["revenue"])})


def by_reason(year):
    x = insights.reasons(in_year(sel, year), top=50)
    return pd.DataFrame() if x.empty else pd.DataFrame({
        "Main reason": x["reason"].map(convert_euro_text), "Reservations": x["bookings"], "Share of flagged %": x["share_of_flagged"] * 100,
        f"Revenue flagged ({code})": to_display(x["revenue_flagged"]), "Suggested action": x["action"]})


@st.fragment
def risk_numbers():
    numbers_panel("num_ins", {"By week": periods(False), "By month": periods(True),
                              "By lead time": by_group("Lead time"), "By deposit": by_group("Deposit type"),
                              "By channel": by_group("Booking source"), "By country": by_group("Guest country (top 10)"),
                              "By guest type": by_group("Returning or first-time guest"),
                              "By customer type": by_group("Customer type"), "By length of stay": by_group("Length of stay"),
                              "By risk band": by_band, "By reason": by_reason},
                  sorted(int(y) for y in d["arrival"].dt.year.dropna().unique()), "HotelSight_risk",
                  label="See all the numbers on this page",
                  note="Pick a table and an arrival year. Weeks run Monday to Sunday and are shown by their Monday.",
                  title="Expected performance",
                  section={"By week": "Revenue", "By month": "Revenue", "By lead time": "Cancellations",
                           "By deposit": "Cancellations", "By risk band": "Cancellations",
                           "By channel": "Channels and guests", "By country": "Channels and guests",
                           "By guest type": "Channels and guests", "By customer type": "Channels and guests",
                           "By length of stay": "Channels and guests", "By reason": "Reasons and actions"})


risk_numbers()

# ------------------------------------------------------------------ the page's Excel report (needs every tab's tables)
def revenue_by_year():
    """One row per arrival year: arrivals, likely cancellations and the booked, flagged and expected revenue."""
    m = insights.monthly(d)
    if m.empty:
        return pd.DataFrame()
    m = m.assign(Y=m["week"].dt.year, nights=(m["expected_revenue"] / m["expected_adr"]).fillna(0.0))
    g = m.groupby("Y").agg(bookings=("bookings", "sum"), flagged=("flagged", "sum"),
                           expected_arrivals=("expected_arrivals", "sum"), revenue=("revenue", "sum"),
                           revenue_flagged=("revenue_flagged", "sum"), expected_revenue=("expected_revenue", "sum"),
                           nights=("nights", "sum")).reset_index()
    out = pd.DataFrame({
        "Arrival year": g["Y"].astype(int).astype(str), "Arrivals": g["bookings"], "Likely to cancel": g["flagged"],
        "Likely to cancel %": g["flagged"] / g["bookings"] * 100, "Expected arrivals": g["expected_arrivals"],
        f"Booked revenue ({code})": to_display(g["revenue"]), f"Revenue flagged ({code})": to_display(g["revenue_flagged"]),
        f"Expected revenue ({code})": to_display(g["expected_revenue"]),
        f"Expected ADR ({code})": to_display(g["expected_revenue"] / g["nights"].where(g["nights"] > 0)),
        "_Expected room nights": g["nights"]})
    out.attrs["describe"] = ("Booked room revenue of each arrival year, and how much of it is expected to be earned "
                             "once the reservations likely to cancel are taken out")
    return out


page_report(
    report_slot, "Expected performance", "ins_report",
    report_rows([
        ("Arrivals", s["bookings"], "saved reservations in the filters", "int"),
        ("Likely to cancel", s["share_flagged"], f"{s['flagged']:,} reservations", "pct"),
        ("Booked room revenue", s["revenue"], "room rate × nights of every reservation", "money"),
        ("Revenue flagged", s["revenue_flagged"], "of the reservations likely to cancel, not a forecast of loss", "money"),
        ("Expected room revenue", s["revenue"] - s["revenue_flagged"], "booked minus flagged", "money"),
        ("Expected arrivals", s["expected_arrivals"], "booked minus likely to cancel", "int"),
        ("Room nights at risk", int(s["nights_flagged"]), "nights of the reservations likely to cancel", "int"),
        *([("Follow-up results", "Included", applied, "text")] if applied else [])]),
    findings_rows(analytics.findings(expected_view(sel), expected=True)),
    subtitle=(f"{len(sel):,} reservations arriving {sel['arrival'].min():%d %b %Y} – {sel['arrival'].max():%d %b %Y}"
              + ("" if week == ALL_WEEKS else f" · week of {week:%d %b %Y}")),
    note="Predicted outcomes of the saved reservations in the page filters. A reservation counts as likely to cancel "
         "at a probability of 50% or more. The findings are patterns in the predictions, not proven causes.",
    years={"Revenue by year": revenue_by_year(),
           "Revenue by month and year": month_year_table(d["arrival"], d["stay_value"], "Booked room revenue")})
