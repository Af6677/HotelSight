"""Risk outlook – what the saved predictions say about upcoming arrivals: when the risk falls, where it comes from,
how it is spread and what to do about it. Every chart can be clicked to see the reservations behind it."""
import sys as _sys, pathlib as _pl  # make app/common.py importable however the page is launched
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from common import (BAR, ALL_UPLOADS, ALL_WEEKS, ALL_YEARS, CANCEL, INK, OUTCOME, PICK_HINT, STAY, chart_card,
                    clickable_chart, convert_euro_text, currency_code, dash, data_stamp, details, euros, kpis,
                    money_short, money_view, nav_link, page_header, pct, picked_row, prediction_filters, row_key, saved_predictions,
                    section, numbers_panel, to_display)
from hotelsight import insights

BAND_COLOURS = ["#BCD3EE", "#7FA8D8", "#4A7FBF", "#1F4E8C"]     # one hue: the higher the risk, the darker
off = {"delta_color": "off", "delta_arrow": "off", "border": True}
ss = st.session_state

page_header("Analyse", "Risk outlook",
            "Arrivals likely to cancel: when, where and why. Click any chart for the reservations behind it.")
data_stamp()

h, data = saved_predictions()
if data is None:
    st.info("No saved predictions yet. Check a reservation or upload a file first, and the outlook appears here.",
            icon=":material/analytics:")
    st.stop()

d, sel, week = prediction_filters(data, "ins")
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
    """Open the action list on the same upload and arrival week."""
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
section("This selection" if week == ALL_WEEKS else f"Week of {week:%d %b %Y}",
        "Compared with the previous week" if prev else "Saved predictions in the filters above")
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

# ------------------------------------------------------------------ over time
@st.fragment
def risk_over_time():
    years = ["All years"] + [str(y) for y in sorted(int(y) for y in d["arrival"].dt.year.dropna().unique())]
    if ss.get("ins_chart_year") not in years:
        ss.pop("ins_chart_year", None)
    chart_year = ss.get("ins_chart_year") or "All years"
    dy = d if chart_year == "All years" else d[d["arrival"].dt.year == int(chart_year)]   # rows on this chart
    w = insights.weekly(dy)
    grain = ss.get("ins_grain") or "Week"
    if grain == "Month":
        w = w.assign(week=w["week"].dt.to_period("M").dt.to_timestamp()).groupby("week", as_index=False).sum(
            numeric_only=True)
        w["share_flagged"] = w["flagged"] / w["bookings"]
    w["key"] = w["week"].dt.strftime("%Y-%m-%d")
    answer = None
    view_now = ss.get("ins_week_view") or "Arrivals"   # the summary line follows the chosen view
    if len(w):
        def when(row):
            return f"{row['week']:%B %Y}" if grain == "Month" else f"the week of {row['week']:%d %b %Y}"
        if view_now == "Share likely to cancel":
            big = w[w["bookings"] >= 5]   # ignore tiny periods, where one booking swings the share
            peak = (big if len(big) else w).sort_values(["share_flagged", "bookings"], ascending=False).iloc[0]
            answer = (f"The highest share likely to cancel is in <b>{when(peak)}</b>: <b>{peak['share_flagged']:.0%}</b> "
                      f"({int(peak['flagged'])} of {int(peak['bookings'])} reservations)"
                      + (", counting periods with at least 5 arrivals." if len(big) else "."))
        elif view_now == "Revenue flagged":
            peak = w.loc[w["revenue_flagged"].idxmax()]
            answer = (f"The most revenue at risk is in <b>{when(peak)}</b>: <b>{money_short(peak['revenue_flagged'])}</b> "
                      f"from {int(peak['flagged'])} reservations likely to cancel.")
        elif view_now == "Expected arrivals":
            peak = w.loc[w["expected_arrivals"].idxmax()]
            answer = (f"The most guests expected to arrive are in <b>{when(peak)}</b>: "
                      f"<b>{int(peak['expected_arrivals'])} of {int(peak['bookings'])}</b> reservations.")
        else:
            peak = w.loc[w["flagged"].idxmax()]
            answer = (f"The most arrivals likely to cancel fall in <b>{when(peak)}</b>: <b>{int(peak['flagged'])} of "
                      f"{int(peak['bookings'])}</b> reservations ({money_short(peak['revenue_flagged'])} at risk).")
    with chart_card("card_ins_weeks", "Arrivals and cancellation risk over time", answer, "risk"):
        c1, c2, c3 = st.columns([2.4, 1, 0.9], vertical_alignment="center")
        view = c1.segmented_control("Show", ["Arrivals", "Share likely to cancel", "Revenue flagged",
                                             "Expected arrivals"], default="Arrivals", key="ins_week_view",
                                    label_visibility="collapsed")
        c2.selectbox("Arrival year", years, key="ins_chart_year", label_visibility="collapsed",
                     help="Show one arrival year on this chart, or all of them.")
        c3.segmented_control("Period", ["Week", "Month"], default="Week", key="ins_grain", label_visibility="collapsed")
        if grain == "Month":
            x = alt.X("yearmonth(week):O", title=None, scale=alt.Scale(paddingOuter=1),
                      axis=alt.Axis(format="%b %Y", formatType="time", labelOverlap="greedy", labelAngle=0))
            tip = alt.Tooltip("week:T", title="Month", format="%B %Y")
        else:
            x = alt.X("yearmonthdate(week):O", title="Week of arrival", scale=alt.Scale(paddingOuter=1),
                      axis=alt.Axis(format="%d %b %Y", formatType="time", labelOverlap="greedy", labelAngle=0,
                                    labelSeparation=10))
            tip = alt.Tooltip("week:T", title="Week of", format="%d %b %Y")
        if view == "Share likely to cancel":
            chart = alt.Chart(w).mark_line(point={"size": 70, "filled": True}, color=BAR, strokeWidth=2.5).encode(
                x=x, y=alt.Y("share_flagged:Q", title="Likely to cancel", axis=alt.Axis(format="%")),
                tooltip=[tip, alt.Tooltip("share_flagged:Q", title="Likely to cancel", format=".1%"),
                         alt.Tooltip("bookings:Q", title="Arrivals")])
        elif view == "Revenue flagged":
            chart = alt.Chart(w.assign(value=to_display(w["revenue_flagged"]))).mark_bar(color=BAR).encode(
                x=x, y=alt.Y("value:Q", title=f"Revenue at risk ({code})", axis=alt.Axis(format="~s")),
                tooltip=[tip, alt.Tooltip("value:Q", title=f"Revenue at risk ({code})", format=",.0f")])
        elif view == "Expected arrivals":
            chart = alt.Chart(w).mark_bar(color=STAY).encode(
                x=x, y=alt.Y("expected_arrivals:Q", title="Guests expected to arrive"),
                tooltip=[tip, alt.Tooltip("expected_arrivals:Q", title="Expected arrivals"),
                         alt.Tooltip("bookings:Q", title="Booked")])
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
        picked_period = clickable_chart(chart, "key", f"ins_weeks_{grain}_{view}", extra, height=240)
        st.caption(PICK_HINT + (" Dashed line: the week chosen in the filters." if extra else ""))

    if picked_period:
        start = pd.Timestamp(picked_period)
        if grain == "Month":
            rows, title = dy[dy["arrival"].dt.to_period("M").dt.to_timestamp() == start], f"Arrivals in {start:%B %Y}"
        else:
            rows, title = dy[dy["week"] == start], f"Arrivals in the week of {start:%d %b %Y}"
        def body():
            reservations(rows, "period")
            if grain == "Week" and st.button("Open this week in the action list", icon=":material/checklist:",
                                             key="ins_open_week"):
                open_week_in_action_list(start)
        details(title, "Every saved reservation arriving in this period, riskiest first.", body)


risk_over_time()

# ------------------------------------------------------------------ where the risk comes from, and how many to call
@st.fragment
def risk_where():
    left, right = st.columns([1.35, 1], gap="medium")
    with left:
        by = ss.get("ins_by") or list(insights.BREAKDOWNS)[0]
        col = insights.BREAKDOWNS[by]
        b = insights.breakdown(sel, col, top=10 if col == "country" else None)
        big = b[b["bookings"] >= max(3, 0.05 * len(sel))]
        answer = None
        if len(big):
            top = big.loc[big["share_flagged"].idxmax()]
            answer = (f"By {by.lower().replace(' (top 10)', '')}, the riskiest group is <b>{top['group']}</b>: "
                      f"<b>{top['share_flagged']:.0%}</b> likely to cancel ({int(top['flagged'])} of {int(top['bookings'])}).")
        with chart_card("card_ins_where", "Cancellation risk by segment", answer, "risk"):
            st.selectbox("Compare by", list(insights.BREAKDOWNS), key="ins_by")
            b = b.assign(revenue=to_display(b["revenue_flagged"]))
            bars = alt.Chart(b).mark_bar(color=BAR, cornerRadiusEnd=3, height={"band": 0.6}).encode(
                y=alt.Y("group:N", sort=list(b["group"]), title=None),
                x=alt.X("share_flagged:Q", title="Likely to cancel", axis=alt.Axis(format="%", tickCount=5),
                        scale=alt.Scale(domain=[0, 1])),
                tooltip=[alt.Tooltip("group:N", title=by), alt.Tooltip("bookings:Q", title="Reservations"),
                         alt.Tooltip("flagged:Q", title="Likely to cancel"),
                         alt.Tooltip("revenue:Q", title=f"Revenue at risk ({code})", format=",.0f")])
            labels = bars.mark_text(align="left", dx=4, color=INK, fontSize=12.5, fontWeight=600).encode(
                text=alt.Text("share_flagged:Q", format=".0%"))
            picked_group = clickable_chart(bars, "group", f"ins_where_{col}", [labels], height=max(150, 36 * len(b)))
            st.caption("Each bar shows the share of that group likely to cancel. Small groups can swing a lot. "
                       + PICK_HINT)

    with right:
        bd = insights.bands(sel)
        vh = bd[bd["band"] == insights.BAND_LABELS[-1]].iloc[0]
        with chart_card("card_ins_bands", "Reservations by risk band",
                        f"<b>{int(vh['bookings']):,} reservations</b> are very high risk ({money_short(vh['revenue'])} "
                        "booked). Contact these first.", "risk"):
            bd = bd.assign(revenue_display=to_display(bd["revenue"]))
            bars = alt.Chart(bd).mark_bar(cornerRadiusEnd=3, height={"band": 0.6}).encode(
                y=alt.Y("band:N", sort=insights.BAND_LABELS, title=None),
                x=alt.X("bookings:Q", title="Reservations"),
                color=alt.Color("band:N", scale=alt.Scale(domain=insights.BAND_LABELS, range=BAND_COLOURS), legend=None),
                tooltip=[alt.Tooltip("band:N", title="Risk"), alt.Tooltip("bookings:Q", title="Reservations"),
                         alt.Tooltip("revenue_display:Q", title=f"Booked revenue ({code})", format=",.0f")])
            labels = alt.Chart(bd).mark_text(align="left", dx=4, color=INK, fontSize=12.5, fontWeight=600).encode(
                y=alt.Y("band:N", sort=insights.BAND_LABELS), x="bookings:Q", text=alt.Text("bookings:Q", format=","))
            picked_band = clickable_chart(bars, "band", "ins_bands", [labels], height=170)
            st.caption("Risk bands by cancellation probability. From 50% a reservation counts as likely to cancel. "
                       + PICK_HINT)
            nav_link("views/actions.py", "Open the action list", ":material/checklist:")

    if picked_group:
        keys = sel[col].astype(str)
        rows = sel[~keys.isin(b["group"])] if picked_group == "Other" else sel[keys == picked_group]
        details(f"{by.replace(' (top 10)', '')}: {picked_group}", "Every saved reservation in this group, riskiest first.",
                lambda: reservations(rows, "group"))
    elif picked_band:
        details(f"Risk band: {picked_band}", "Every saved reservation in this band, riskiest first.",
                lambda: reservations(sel[sel["risk_band"].astype(str) == picked_band], "band"))


risk_where()

# ------------------------------------------------------------------ reasons and actions
@st.fragment
def risk_reasons():
    r = insights.reasons(sel)
    if r.empty:
        with chart_card("card_ins_reasons", "Main risk reasons and recommended actions"):
            st.caption("No reservation in this selection is flagged as likely to cancel.")
    else:
        top_r = r.iloc[0]
        with chart_card("card_ins_reasons", "Main risk reasons and recommended actions",
                        f"The most common reason is <b>{convert_euro_text(top_r['reason'])}</b> "
                        f"({top_r['share_of_flagged']:.0%} of flagged reservations). Suggested: {top_r['action']}"):
            rv = pd.DataFrame({"Main reason": r["reason"].map(convert_euro_text), "Suggested action": r["action"],
                               "Reservations": r["bookings"],
                               "Share of flagged": r["share_of_flagged"] * 100})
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
        chosen = picked_row(event, "ins_reason_table")
        if chosen is not None:
            reason = r.iloc[chosen]["reason"]
            f = sel[(sel["flagged"] == 1) & (sel["reason"] != "")]
            details(f"Main reason: {convert_euro_text(reason)}",f"Suggested action: {r.iloc[chosen]['action']}",
                    lambda: reservations(f[insights.reason_key(f) == reason], "reason"))


risk_reasons()

# ------------------------------------------------------------------ every number on the page, one table at a time
def in_year(rows, year):
    return rows if year is None else rows[rows["arrival"].dt.year == year]


def periods(monthly):
    def build(year):
        x = insights.weekly(in_year(d, year))
        if monthly:
            x = x.assign(week=x["week"].dt.to_period("M").dt.to_timestamp()).groupby("week", as_index=False).sum(
                numeric_only=True)
            x["share_flagged"] = x["flagged"] / x["bookings"]
        if x.empty:
            return pd.DataFrame()
        t = pd.DataFrame({
            "Month" if monthly else "Week of": x["week"].dt.strftime("%B %Y" if monthly else "%d %b %Y"),
            "Arrivals": x["bookings"], "Likely to cancel": x["flagged"], "Likely to cancel %": x["share_flagged"] * 100,
            "Expected arrivals": x["expected_arrivals"], f"Revenue flagged ({code})": to_display(x["revenue_flagged"])})
        total = pd.DataFrame([{t.columns[0]: "Total", "Arrivals": x["bookings"].sum(),
                               "Likely to cancel": x["flagged"].sum(),
                               "Likely to cancel %": x["flagged"].sum() / x["bookings"].sum() * 100,
                               "Expected arrivals": x["expected_arrivals"].sum(),
                               f"Revenue flagged ({code})": to_display(x["revenue_flagged"].sum())}])
        return pd.concat([t, total], ignore_index=True)
    return build


def by_group(year):
    by = ss.get("ins_by") or list(insights.BREAKDOWNS)[0]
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
    numbers_panel("num_ins", {"By week": periods(False), "By month": periods(True), "By group": by_group,
                              "By risk band": by_band, "By reason": by_reason},
                  sorted(int(y) for y in d["arrival"].dt.year.dropna().unique()), "HotelSight_risk",
                  label="See all the numbers on this page",
                  note="Pick a table and an arrival year. By group follows the 'Compare by' choice above. Weeks run "
                       "Monday to Sunday and are shown by their Monday.")


risk_numbers()
