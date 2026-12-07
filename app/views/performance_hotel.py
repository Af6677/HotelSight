"""Hotel performance – how the two hotels performed in the historical bookings (descriptive, looks back)."""
import sys as _sys, pathlib as _pl  # make app/common.py importable however the page is launched
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))

import altair as alt
import pandas as pd
import streamlit as st

from common import (data_stamp, BAR, CANCEL, DATA_CURRENT, DATA_HISTORY, INK, PICK_HINT, SECOND, SEQ, STAY, base_chart,
                    booking_history, chart_card, clickable_chart, currency_code, dash, details, euros, get_countries, icon,
                    kpis, money_short, money_view, nav_link, numbers_panel, PAL, page_header, pct, saved_predictions,
                    section, styled,
                    show_chart, takeaway, to_display)
from hotelsight import analytics
from hotelsight.insights import LEAD_LABELS

ALL = "All"
MONTH_AXIS = alt.Axis(format="%b %Y", formatType="time", labelOverlap="greedy", labelAngle=0, labelSeparation=12)


def bookings() -> pd.DataFrame:
    return booking_history()


@st.cache_data(show_spinner=False)
def nights_sold() -> pd.DataFrame:
    return analytics.rooms_sold_by_night(bookings())


page_header("Analyse", "Hotel performance",
            "Revenue, demand and cancellations, from the booking history or the current predicted bookings.")
data_stamp()

mode = st.segmented_control("Data", [DATA_HISTORY, DATA_CURRENT], default=DATA_HISTORY, key="perf_mode",
                            label_visibility="collapsed",
                            help="Booking history dataset: real results of past bookings. Current predicted bookings: "
                                 "expected results of the reservations you checked or uploaded.") or DATA_HISTORY
expected = mode == DATA_CURRENT


def L(actual_text, expected_text):
    """The label for the current data: real results or expected results."""
    return expected_text if expected else actual_text


if expected:
    saved, _ = saved_predictions()
    d_all = analytics.from_predictions(saved) if saved is not None else pd.DataFrame()
    if d_all.empty:
        st.info("No saved predictions yet. Check a reservation or upload a file, and their expected results appear "
                "here.", icon=":material/insights:")
        st.stop()
    st.html(f'<div class="hs-note">{icon("insights")}<span><b>Expected results</b> for the {len(d_all):,} reservations you '
            'checked or uploaded, from the model: reservations flagged as likely to cancel count as expected '
            'cancellations, the rest as expected stays. They update every time a prediction is saved. They are not '
            'real results, and a reservation saved more than once is counted once.</span></div>')
else:
    d_all = bookings()
    st.caption("Real results of 119,208 bookings at both hotels, with arrivals from July 2015 to August 2017.")
code = currency_code()

with st.container(key="card_perf_filters"):
    c1, c2, c3 = st.columns([1.2, .9, .9])
    hotel = c1.selectbox("Property", [ALL, "City Hotel", "Resort Hotel"], key="perf_hotel",
                         format_func=lambda h: "Both hotels" if h == ALL else h)
    years = sorted(int(y) for y in d_all["year"].dropna().unique())
    year = c2.selectbox("Arrival year", [ALL] + years, key="perf_year",
                        format_func=lambda y: "All years" if y == ALL else str(y))
    month = c3.selectbox("Arrival month", [ALL] + list(range(1, 13)), key="perf_month",
                         format_func=lambda m: "All months" if m == ALL else pd.Timestamp(2000, m, 1).strftime("%B"))

d_h = d_all if hotel == ALL else d_all[d_all["hotel"] == hotel]


def period(df, y):
    out = df if y == ALL else df[df["year"] == y]
    return out if month == ALL else out[out["arrival"].dt.month == month]


d = period(d_h, year)


@st.cache_data(show_spinner=False, max_entries=300)
def _history_analysis(fn, hotel_, year_, month_, args, kwargs):
    x = bookings()
    x = x if hotel_ == ALL else x[x["hotel"] == hotel_]
    x = x if year_ == ALL else x[x["year"] == year_]
    x = x if month_ == ALL else x[x["arrival"].dt.month == month_]
    return getattr(analytics, fn)(x, *args, **dict(kwargs))


def A(fn, *args, **kwargs):
    """analytics.fn on the bookings in the filters. For the booking history the result is cached, so clicking
    around the page does not recalculate 119,208 bookings each time."""
    if expected:
        return getattr(analytics, fn)(d, *args, **kwargs)
    return _history_analysis(fn, hotel, year, month, args, tuple(sorted(kwargs.items())))
if d.empty:
    st.warning("There are no reservations for this property and period. Try another month or year.",
               icon=":material/filter_alt_off:")
    st.stop()
prev = None
if year != ALL:                                      # same months one year earlier, for a fair comparison
    months = d["arrival"].dt.month.unique()
    p = d_h[(d_h["year"] == year - 1) & d_h["arrival"].dt.month.isin(months)]
    prev = analytics.summary(p) if len(p) else None
s = analytics.summary(d)


def change(now, before, kind="pct"):
    if prev is None or before is None or before != before or before == 0:
        return None
    if kind == "pts":
        return f"{(now - before) * 100:+.1f} pts vs last year"
    return f"{(now - before) / before:+.1%} vs last year"


off = {"delta_color": "off", "delta_arrow": "off", "border": True}
section(L("Performance summary", "Expected performance"),
        "Compared with the same months a year earlier" if prev else
        L("Stayed bookings for revenue, all bookings for cancellations",
          "Reservations not flagged for revenue, flagged reservations for risk"))
k = kpis("perf_a", ["payments", "sell", "bed", "event_available"])
k[0].metric(L("Room revenue", "Expected room revenue"), euros(s["room_revenue"]), change(s["room_revenue"], prev and prev["room_revenue"]),
            border=True, help=L("Room rate × nights of the bookings that stayed (checked out).",
                                "Room rate × nights of the reservations not flagged as likely to cancel."))
k[1].metric(L("Average daily rate (ADR)", "Expected ADR"), euros(s["adr"]), change(s["adr"], prev and prev["adr"]), border=True,
            help="Room revenue divided by rooms sold.")
k[2].metric(L("Rooms sold", "Expected rooms sold"), f"{int(s['rooms_sold']):,}", change(s["rooms_sold"], prev and prev["rooms_sold"]),
            border=True, help=L("Room nights of the bookings that stayed.",
                                "Room nights of the reservations not flagged as likely to cancel."))
k[3].metric(L("Bookings", "Predicted reservations"), f"{s['bookings']:,}", change(s["bookings"], prev and prev["bookings"]), border=True,
            help="All bookings with an arrival in this period, including cancelled ones.")
k = kpis("perf_b", ["event_busy", "money_off", "nights_stay", "schedule"], {0: "coral", 1: "coral"})
k[0].metric(L("Cancellation rate", "Likely to cancel"), pct(s["cancel_rate"]), change(s["cancel_rate"], prev and prev["cancel_rate"], "pts"),
            delta_color="inverse", border=True,
            help=L("Cancelled and no-show bookings as a share of all bookings.",
                   "Reservations flagged as likely to cancel (probability 50% or more)."))
k[1].metric(L("Revenue lost to cancellations", "Revenue at risk"), euros(s["revenue_lost"]),
            change(s["revenue_lost"], prev and prev["revenue_lost"]), delta_color="inverse", border=True,
            help=L("Booked room value (room rate × nights) of cancelled and no-show bookings.",
                   "Room rate × nights of the reservations flagged as likely to cancel. Not a forecast of lost "
                   "revenue."))
k[2].metric("Average length of stay", f"{s['avg_stay']:.1f} nights",
            L(f"no-shows {pct(s['no_show_rate'])}", "of expected stays"), **off)
k[3].metric("Average booking lead time", f"{s['avg_lead']:.0f} days", "booked before arrival", **off)

tab_find, tab_rev, tab_can, tab_mix, *rest = st.tabs(
    ["Key findings", "Revenue", "Cancellations", "Channels and guests"] + ([] if expected else ["Model value"]))
BEST, OTHER = "Highlighted", "Other"


STATUS = {"Check-Out": "Stayed", "Canceled": "Cancelled", "No-Show": "No-show"}


def group_table(df, label):
    """A by_group() table as the manager reads it: how many, how risky and how much money, nothing more."""
    if df is None or df.empty:
        return pd.DataFrame()
    return pd.DataFrame({label: df["group"], "Bookings": df["bookings"], "Share of bookings %": df["share"] * 100,
                         f"{L('Cancelled', 'Likely to cancel')} %": df["cancel_rate"] * 100,
                         f"{L('Room revenue', 'Expected room revenue')} ({code})": to_display(df["room_revenue"]),
                         f"{L('Revenue lost', 'Revenue at risk')} ({code})": to_display(df["revenue_lost"])})


def by_arrival_year(source, year):
    return source if year is None else source[source["year"] == year]


def groups(column, label, order=None, top=None, rename=None, source=None):
    """A numbers-panel table builder for one group chart (lead time, deposit, channel ...)."""
    def build(year):
        g = analytics.by_group(by_arrival_year(d if source is None else source, year), column, top=top, order=order)
        if rename is not None and len(g):
            g = g.assign(group=g["group"].map(lambda c: rename.get(c, c)))
        return group_table(g, label)
    return build


MEASURES = {"Room revenue": ("room_revenue", "money"), "Bookings": ("bookings", "count"),
            "Cancellation rate": ("cancel_rate", "rate"), "ADR": ("adr", "money"),
            "Rooms sold": ("rooms_sold", "count"), "Revenue lost": ("revenue_lost", "money")}


def totals(df):
    """One 'Total' row for a set of months: sums, with the rates worked out again from the sums."""
    t = df[["bookings", "cancelled", "rooms_sold", "room_revenue", "revenue_lost"]].sum()
    return {"bookings": t["bookings"], "cancelled": t["cancelled"], "rooms_sold": t["rooms_sold"],
            "room_revenue": t["room_revenue"], "revenue_lost": t["revenue_lost"],
            "cancel_rate": t["cancelled"] / t["bookings"] if t["bookings"] else float("nan"),
            "adr": t["room_revenue"] / t["rooms_sold"] if t["rooms_sold"] else float("nan")}


def month_rows(df):
    """One year: a row per month and a Total row, every measure side by side."""
    t = totals(df)
    total = pd.DataFrame([{"month": pd.NaT, **t, "revenue_growth": float("nan")}])
    x = pd.concat([df[list(total.columns)], total], ignore_index=True)
    return pd.DataFrame({
        "Month": list(df["month"].dt.strftime("%B")) + ["Total"], "Bookings": x["bookings"],
        f"{L('Cancelled', 'Likely to cancel')} %": x["cancel_rate"] * 100, "Rooms sold": x["rooms_sold"],
        f"ADR ({code})": to_display(x["adr"]),
        f"{L('Room revenue', 'Expected room revenue')} ({code})": to_display(x["room_revenue"]),
        f"{L('Revenue lost', 'Revenue at risk')} ({code})": to_display(x["revenue_lost"]),
        "Revenue vs same month last year %": x["revenue_growth"] * 100})


def year_by_year(df, measure):
    """Months down, years across, for one measure, with a Total row and the change in the latest year."""
    col, kind = MEASURES[measure]
    x = df.assign(Y=df["month"].dt.year, M=df["month"].dt.month)
    years = sorted(int(y) for y in x["Y"].unique())
    suffix = {"money": f" ({code})", "rate": " %", "count": ""}[kind]
    if measure == "ADR":
        suffix = f" ADR ({code})"
    rows = []
    for m in range(1, 13):
        row = {"Month": pd.Timestamp(2000, m, 1).strftime("%B")}
        for y in years:
            v = x.loc[(x["Y"] == y) & (x["M"] == m), col]
            row[y] = float(v.iloc[0]) if len(v) else float("nan")
        rows.append(row)
    table = pd.DataFrame(rows).dropna(how="all", subset=years)
    table = pd.concat([table, pd.DataFrame([{"Month": "Total", **{y: totals(x[x["Y"] == y])[col] for y in years}}])],
                      ignore_index=True)
    if len(years) >= 2:
        a, b = years[-2], years[-1]
        both = [m for m in range(1, 13) if ((x["Y"] == a) & (x["M"] == m)).any() and ((x["Y"] == b) & (x["M"] == m)).any()]
        last = len(table) - 1                                  # the Total row: compare like with like
        ta, tb = (totals(x[(x["Y"] == y) & x["M"].isin(both)])[col] if both else float("nan") for y in (a, b))
        if kind == "rate":
            table[f"{b} vs {a} (pts)"] = (table[b] - table[a]) * 100
            table.loc[last, f"{b} vs {a} (pts)"] = (tb - ta) * 100
        else:
            table[f"{b} vs {a} %"] = (table[b] - table[a]) / table[a] * 100
            table.loc[last, f"{b} vs {a} %"] = (tb - ta) / ta * 100 if ta else float("nan")
    for y in years:
        values = table[y] * 100 if kind == "rate" else (to_display(table[y]) if kind == "money" else table[y])
        table[y] = values
    return table.rename(columns={y: f"{y}{suffix}" for y in years})


def months(key, default="Room revenue"):
    """Numbers-panel builder for the monthly charts: all years side by side for one measure, or one year in full."""
    def build(year):
        mdf = analytics.monthly(d)
        if year is None and mdf["month"].dt.year.nunique() > 1:
            measure = st.segmented_control("Measure", list(MEASURES), default=default,
                                           key=f"num_measure_{key}_{mode}", label_visibility="collapsed") or default
            st.caption("Months down, years across. A dash means no arrivals in that month in the data"
                       + L(" (it runs from July 2015 to August 2017, so 2015 and 2017 are part years)", "")
                       + ". The change on the Total row compares only the months both years have.")
            return year_by_year(mdf, measure)
        return month_rows(mdf if year is None else mdf[mdf["month"].dt.year == year])
    return build


def bookings_detail(rows, key, compare=None):
    """What sits behind a clicked bar: its headline figures and every booking in it, with a download."""
    t = analytics.summary(rows)
    m = kpis(f"drill_{key}", ["receipt_long", "event_busy", "payments", "money_off"], {1: "coral", 3: "coral"})
    m[0].metric("Bookings", f"{t['bookings']:,}", f"{int(t['rooms_sold']):,} room nights {L('sold', 'expected')}",
                **off)
    m[1].metric(L("Cancellation rate", "Likely to cancel"), pct(t["cancel_rate"]),
                f"{(t['cancel_rate'] - compare) * 100:+.1f} pts vs all" if compare is not None else None,
                delta_color="inverse", border=True)
    m[2].metric(L("Room revenue", "Expected room revenue"), euros(t["room_revenue"]), f"ADR {euros(t['adr'])}", **off)
    m[3].metric(L("Revenue lost", "Revenue at risk"), euros(t["revenue_lost"]), "room rate × nights", **off)
    r = rows.sort_values("arrival")
    cols = {"Arrival": r["arrival"].dt.strftime("%d %b %Y"), "Property": r["hotel"]}
    if expected:
        cols.update({"Reference": dash(r["reference"]), "Risk": r["probability"] * 100})
    cols.update({L("Result", "Expected result"): r["status"].replace(STATUS), "Nights": r["nights"],
                 "Room rate (EUR)": r["adr"], "Stay value (EUR)": r["value"], "Lead time (days)": r["lead_time"],
                 "Deposit": r["deposit"], "Booking source": r["segment"], "Customer type": r["customer"],
                 "Country": r["country"], "Guest": r["guest"]})
    table = pd.DataFrame(cols)
    view, cfg = money_view(table, ["Room rate (EUR)", "Stay value (EUR)"])
    if expected:
        cfg["Risk"] = st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100, width=100)
    st.caption(f"{len(table):,} bookings, soonest arrival first. Scroll the table, or download it.")
    st.dataframe(view, hide_index=True, width="stretch", height=min(38 + 35 * len(view), 340), column_config=cfg)
    st.download_button("Download these bookings (CSV)", table.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"HotelSight_{key}_bookings.csv", mime="text/csv", icon=":material/download:",
                       key=f"dl_drill_{key}")


def month_detail(month_key, key):
    when = pd.Timestamp(month_key)
    rows = d_h[d_h["month"] == when]
    where = "both hotels" if hotel == ALL else hotel
    def body():
        last = d_h[d_h["month"] == when - pd.DateOffset(years=1)]
        if len(last):
            b = analytics.summary(last)
            st.caption(f"Same month a year earlier: {euros(b['room_revenue'])} room revenue, "
                       f"{pct(b['cancel_rate'])} {L('cancelled', 'likely to cancel')}, {b['bookings']:,} bookings.")
        bookings_detail(rows, key, analytics.summary(d_h)["cancel_rate"])
        seg = analytics.by_group(rows, "segment")
        if len(seg):
            st.html('<div class="hs-sub">By booking source this month</div>')
            st.dataframe(styled(group_table(seg, "Booking source")), hide_index=True, width="stretch")
    details(f"{when:%B %Y}", f"Every booking arriving this month at {where}.", body)


def group_detail(column, label, value, shown, key):
    keys = d[column].astype(str)
    rows = d[~keys.isin(shown)] if value == "Other" else d[keys == value]
    details(f"{label}: {value}", "Every booking in this group, for the property and period in the filters.",
            lambda: bookings_detail(rows, key, s["cancel_rate"]))


def rate_bars(df, order=None, height=None, column=None, label="Group", key=None):
    """Horizontal bars of the cancellation rate per group, each labelled with its percentage. With a column, the
    bars can be clicked; returns (column, label, value, shown groups) for group_detail, or None."""
    df = df.assign(lost=to_display(df["revenue_lost"]))
    bars = alt.Chart(df).mark_bar(color=BAR, cornerRadiusEnd=3, height={"band": .6}).encode(
        y=alt.Y("group:N", sort=order or list(df["group"]), title=None),
        x=alt.X("cancel_rate:Q", title=L("Cancelled", "Likely to cancel"), axis=alt.Axis(format="%", tickCount=5),
                scale=alt.Scale(domain=[0, 1])),
        tooltip=[alt.Tooltip("group:N", title="Group"), alt.Tooltip("bookings:Q", title="Bookings", format=","),
                 alt.Tooltip("cancel_rate:Q", title=L("Cancelled", "Likely to cancel"), format=".1%"),
                 alt.Tooltip("lost:Q", title=f"{L('Revenue lost', 'Revenue at risk')} ({code})", format=",.0f")])
    text = bars.mark_text(align="left", dx=4, color=INK, fontSize=12.5, fontWeight=600).encode(
        text=alt.Text("cancel_rate:Q", format=".0%"))
    if column is None:
        show_chart(base_chart((bars + text).properties(height=height or max(120, 36 * len(df)))))
        return None
    value = clickable_chart(bars, "group", f"perf_{key}_{mode}", [text], height=height or max(120, 36 * len(df)))
    st.caption(PICK_HINT)
    return (column, label, value, list(df["group"])) if value else None


def show_details(picks, key):
    for i, p in enumerate(x for x in picks if x):
        group_detail(*p, f"{key}_{i}")


# ------------------------------------------------------------------ key findings (first: the plain summary)
TONE = {"risk": ("warning", "hs-find risk"), "good": ("thumb_up", "hs-find good"), "info": ("insights", "hs-find")}
@st.fragment
def findings_tab():
    f = A("findings", expected=expected)
    st.caption(L("What the bookings in the filters above say, in plain words, with a suggested action for each. "
                 "These are patterns in past data, not proven causes.",
                 "What your predicted reservations say, in plain words. They change as you add predictions."))
    if not f:
        st.caption("Not enough reservations in this selection for findings yet.")
    cols = st.columns(2, gap="medium")
    for i, item in enumerate(f):
        ic, cls = TONE[item["kind"]]
        with cols[i % 2].container(key=f"card_find_{i}"):
            st.html(f'<div class="{cls}"><div class="hs-card-title">{icon(ic)} {item["title"]}</div>'
                    f'<p>{item["finding"]}</p><div class="hs-act"><span class="hs-label">Suggested action</span>'
                    f'{item["action"]}</div></div>')
    st.html(f'<div class="hs-note">{icon("info")}<span>Occupancy rate and RevPAR need each hotel\'s number of rooms, '
            'which the dataset does not include, so rooms sold is shown instead.</span></div>')
    if expected:
        nav_link("views/actions.py", "Open the action list for these reservations", ":material/checklist:")



with tab_find:
    findings_tab()

# ------------------------------------------------------------------ revenue
@st.fragment
def revenue_tab():
    m = analytics.monthly(period(d_h, year) if month == ALL else d_h if year == ALL else d_h[d_h["year"] == year])
    m = m.assign(rev=to_display(m["room_revenue"]), adr_d=to_display(m["adr"]),
                 mkey=m["month"].dt.strftime("%Y-%m-%d"))
    rev_pick = None
    if len(m):
        best, worst = m.loc[m["room_revenue"].idxmax()], m.loc[m["room_revenue"].idxmin()]
        hi, lo = m.loc[m["adr"].idxmax()], m.loc[m["adr"].idxmin()]
        m["tag"] = (m["month"] == best["month"]).map({True: BEST, False: OTHER})
        left, right = st.columns(2, gap="medium")
        with left:
            with chart_card("card_perf_rev", L("Room revenue by month", "Expected room revenue by month"),
                            f"<b>{best['month']:%B %Y}</b> brought the most room revenue "
                            f"(<b>{money_short(best['room_revenue'])}</b>), <b>{worst['month']:%B %Y}</b> the least "
                            f"({money_short(worst['room_revenue'])})."):
                rev_pick = clickable_chart(alt.Chart(m).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
                    x=alt.X("yearmonth(month):O", title=None, axis=MONTH_AXIS),
                    y=alt.Y("rev:Q", title=f"{L('Room revenue', 'Expected room revenue')} ({code})",
                            axis=alt.Axis(format="~s")),
                    color=alt.Color("tag:N", scale=alt.Scale(domain=[BEST, OTHER], range=["#1E40AF", "#93B4EA"]),
                                    legend=None),
                    tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"),
                             alt.Tooltip("rev:Q", title=f"Room revenue ({code})", format=",.0f"),
                             alt.Tooltip("revenue_growth:Q", title="vs same month last year", format="+.1%"),
                             alt.Tooltip("rooms_sold:Q", title="Rooms sold", format=",")]),
                    "mkey", f"perf_rev_{mode}", height=240)
                st.caption("Darker bar: the best month. Hover a bar for the change against the same month last year. "
                           + PICK_HINT)
        with right:
            with chart_card("card_perf_adr", L("Average daily rate by month",
                                               "Expected average daily rate by month"),
                            f"Rooms were most expensive in <b>{hi['month']:%B %Y}</b> (<b>{euros(hi['adr'])}</b> a night) "
                            f"and cheapest in <b>{lo['month']:%B %Y}</b> ({euros(lo['adr'])})."):
                show_chart(base_chart(alt.Chart(m).mark_line(point=True, color=BAR, strokeWidth=2.5).encode(
                    x=alt.X("yearmonth(month):O", title=None, axis=MONTH_AXIS),
                    y=alt.Y("adr_d:Q", title=f"Average price per night ({code})"),
                    tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"),
                             alt.Tooltip("adr_d:Q", title=f"Average price per night ({code})", format=",.2f")])
                    .properties(height=240)))
                st.caption("This is the average daily rate (ADR): room revenue divided by rooms sold. Its numbers are "
                           "in 'See all the numbers in this tab' below (By month, ADR).")
        if rev_pick:
            month_detail(rev_pick, "perf_rev_month")

    with st.expander("More detail: busiest nights, when bookings are made and length of stay",
                     icon=":material/expand_more:"):
        n = analytics.rooms_sold_by_night(d_all) if expected else nights_sold()
        n = n if hotel == ALL else n[n["hotel"] == hotel]
        if year != ALL:
            n = n[n["night"].dt.year == year]
        if month != ALL:
            n = n[n["night"].dt.month == month]
        nd = n.groupby("night", as_index=False)["rooms"].sum()
        if len(nd):
            peak = nd.loc[nd["rooms"].idxmax()]
            with chart_card("card_perf_nights", "Rooms sold per night",
                            f"The busiest night was <b>{peak['night']:%A %d %B %Y}</b> with <b>{int(peak['rooms'])} "
                            f"rooms</b> {L('sold', 'expected')}. Plan staff and prices for nights like this."):
                show_chart(base_chart(alt.Chart(nd).mark_area(color=STAY, opacity=.3, line={"color": STAY}).encode(
                    x=alt.X("night:T", title=None, axis=alt.Axis(format="%b %Y", labelOverlap="greedy")),
                    y=alt.Y("rooms:Q", title=L("Rooms sold", "Expected rooms sold")),
                    tooltip=[alt.Tooltip("night:T", title="Night", format="%a %d %b %Y"),
                             alt.Tooltip("rooms:Q", title="Rooms")]).properties(height=200)))
        pk = A("pickup")
        if len(pk):
            top_pk = pk.loc[pk["bookings"].idxmax()]
            keep_l, lost_l = L("Kept", "Expected to stay"), L("Later cancelled", "Likely to cancel")
            long = pd.concat([pk.assign(Series=keep_l, count=pk["bookings"] - pk["cancelled"]),
                              pk.assign(Series=lost_l, count=pk["cancelled"])])
            with chart_card("card_perf_pickup", "Booking pickup by month booked",
                            f"Most bookings were made in <b>{top_pk['made']:%B %Y}</b> "
                            f"({int(top_pk['bookings']):,}), and <b>{top_pk['cancelled'] / top_pk['bookings']:.0%}</b> "
                            f"of those were {L('later cancelled', 'flagged as likely to cancel')}."):
                show_chart(base_chart(alt.Chart(long).mark_bar().encode(
                    x=alt.X("yearmonth(made):O", title="Month the booking was made", axis=MONTH_AXIS),
                    y=alt.Y("count:Q", title="Bookings made"),
                    color=alt.Color("Series:N", scale=alt.Scale(domain=[keep_l, lost_l], range=[STAY, CANCEL]),
                                    legend=alt.Legend(orient="top", title=None)),
                    tooltip=[alt.Tooltip("made:T", title="Booked in", format="%B %Y"), "Series:N",
                             alt.Tooltip("count:Q", title="Bookings")]).properties(height=200)))
                st.caption("This is booking pickup. The first and last months are incomplete.")
        ls = analytics.by_group(d[d["stayed"] == 1], "stay_band", order=analytics.STAY_LABELS)
        stay_pick = None
        if len(ls):
            common = ls.loc[ls["share"].idxmax()]
            ls = ls.assign(rev=to_display(ls["room_revenue"]))
            with chart_card("card_perf_stay", "Length of stay",
                            f"The most common stay is <b>{common['group']}</b> (<b>{common['share']:.0%}</b> of stays). "
                            f"The average stay is <b>{s['avg_stay']:.1f} nights</b>."):
                bars = alt.Chart(ls).mark_bar(color=STAY, cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
                    x=alt.X("group:N", sort=analytics.STAY_LABELS, title=None, axis=alt.Axis(labelAngle=0)),
                    y=alt.Y("share:Q", title="Share of stays", axis=alt.Axis(format="%")),
                    tooltip=[alt.Tooltip("group:N", title="Stay"), alt.Tooltip("bookings:Q", title="Stays", format=","),
                             alt.Tooltip("rev:Q", title=f"Room revenue ({code})", format=",.0f")])
                labels = bars.mark_text(dy=-7, color=INK, fontSize=12.5, fontWeight=600).encode(
                    text=alt.Text("share:Q", format=".0%"))
                stay_pick = clickable_chart(bars, "group", f"perf_stay_{mode}", [labels], height=200)
                st.caption(PICK_HINT)
            if stay_pick:
                group_detail("stay_band", "Length of stay", stay_pick, list(ls["group"]), "perf_stay_group")

    report = analytics.monthly(d)
    if len(report):
        st.download_button(L("Download the monthly performance report (CSV)",
                             "Download the expected monthly performance (CSV)"),
                           report.rename(columns={"month": "Month", "bookings": "Bookings", "cancelled": "Cancelled",
                                                  "cancel_rate": "Cancellation rate", "room_revenue": "Room revenue (EUR)",
                                                  "rooms_sold": "Rooms sold", "adr": "ADR (EUR)",
                                                  "revenue_lost": "Revenue lost (EUR)",
                                                  "revenue_last_year": "Room revenue same month last year (EUR)",
                                                  "revenue_growth": "Revenue growth"})
                           .assign(Month=lambda x: x["Month"].dt.strftime("%Y-%m")).round(4)
                           .to_csv(index=False).encode("utf-8-sig"),
                           file_name=L("HotelSight_monthly_performance.csv",
                                       "HotelSight_expected_monthly_performance.csv"), mime="text/csv",
                           icon=":material/download:", key="perf_dl")

    def stays(year):
        g = analytics.by_group(by_arrival_year(d[d["stayed"] == 1], year), "stay_band", order=analytics.STAY_LABELS)
        return pd.DataFrame() if g.empty else pd.DataFrame({
            "Length of stay": g["group"], "Stays": g["bookings"], "Share of stays %": g["share"] * 100,
            f"{L('Room revenue', 'Expected room revenue')} ({code})": to_display(g["room_revenue"])})

    def pickup(year):
        k_, l_ = L("Kept", "Expected to stay"), L("Later cancelled", "Likely to cancel")
        x = analytics.pickup(by_arrival_year(d, year))
        return pd.DataFrame({"Month booked": x["made"].dt.strftime("%B %Y"), "Bookings made": x["bookings"],
                             k_: x["bookings"] - x["cancelled"], l_: x["cancelled"],
                             f"{l_} %": x["cancelled"] / x["bookings"] * 100})

    def busiest(year):
        x = analytics.rooms_sold_by_night(d_all) if expected else nights_sold()
        x = x if hotel == ALL else x[x["hotel"] == hotel]
        x = x[x["night"].dt.year.isin(d["year"].unique() if year is None else [year])]
        if month != ALL:
            x = x[x["night"].dt.month == month]
        x = x.groupby("night", as_index=False)["rooms"].sum().nlargest(31, "rooms")
        return pd.DataFrame({"Night": x["night"].dt.strftime("%a %d %b %Y"),
                             L("Rooms sold", "Expected rooms sold"): x["rooms"]})

    numbers_panel("num_rev", {"By month": months("rev"), "Length of stay": stays, "Booking pickup": pickup,
                              "Busiest nights": busiest},
                  sorted(int(y) for y in d["year"].unique()), "HotelSight",
                  note="Pick a table and a year. Busiest nights lists the 31 busiest nights, busiest first.")



with tab_rev:
    revenue_tab()

# ------------------------------------------------------------------ cancellations
@st.fragment
def cancellations_tab():
    mm = A("monthly")
    can_pick = None
    left, right = st.columns(2, gap="medium")
    with left:
        if len(mm):
            top_m, low_m = mm.loc[mm["cancel_rate"].idxmax()], mm.loc[mm["cancel_rate"].idxmin()]
            mm = mm.assign(lost=to_display(mm["revenue_lost"]), mkey=mm["month"].dt.strftime("%Y-%m-%d"))
            with chart_card("card_perf_cmonth", L("Cancellation rate by month", "Share likely to cancel by month"),
                            f"<b>{top_m['month']:%B %Y}</b> had the highest rate (<b>{top_m['cancel_rate']:.0%}</b>), "
                            f"<b>{low_m['month']:%B %Y}</b> the lowest ({low_m['cancel_rate']:.0%}).", "risk"):
                can_pick = clickable_chart(alt.Chart(mm).mark_line(point={"size": 70, "filled": True}, color=BAR,
                                                                   strokeWidth=2.5).encode(
                    x=alt.X("yearmonth(month):O", title=None, axis=MONTH_AXIS),
                    y=alt.Y("cancel_rate:Q", title=L("Bookings cancelled", "Likely to cancel"),
                            axis=alt.Axis(format="%")),
                    tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"),
                             alt.Tooltip("cancel_rate:Q", title=L("Cancelled", "Likely to cancel"), format=".1%"),
                             alt.Tooltip("lost:Q", title=f"{L('Revenue lost', 'Revenue at risk')} ({code})",
                                         format=",.0f"),
                             alt.Tooltip("bookings:Q", title="Bookings", format=",")]), "mkey",
                    f"perf_cmonth_{mode}", height=230)
                st.caption(PICK_HINT.replace("a bar", "a point"))
    with right:
        if expected:
            with chart_card("card_perf_timing", "Cancellation timing before arrival"):
                st.caption("This needs the date each booking was really cancelled, so it is only shown for the "
                           "booking history dataset.")
        else:
            t = A("cancel_timing")
            days = d["cancel_days_before"].dropna()
            if len(days):
                top_t = t.loc[t["share"].idxmax()]
                with chart_card("card_perf_timing", "Cancellation timing before arrival",
                                f"Most cancellations come <b>{top_t['band']}</b> before arrival "
                                f"(<b>{top_t['share']:.0%}</b>). Half cancel <b>{days.median():.0f} days or more</b> "
                                "ahead, so set the free-cancellation deadline before that."):
                    bars = alt.Chart(t).mark_bar(color=BAR, cornerRadiusEnd=3, height={"band": .6}).encode(
                        y=alt.Y("band:N", sort=analytics.TIMING_LABELS, title="Days before arrival"),
                        x=alt.X("share:Q", title="Share of cancellations", axis=alt.Axis(format="%")),
                        tooltip=[alt.Tooltip("band:N", title="Cancelled"),
                                 alt.Tooltip("cancellations:Q", title="Cancellations", format=",")])
                    labels = bars.mark_text(align="left", dx=4, color=INK, fontSize=12, fontWeight=600).encode(
                        text=alt.Text("share:Q", format=".0%"))
                    show_chart(base_chart((bars + labels).properties(height=230)))

    if can_pick:
        month_detail(can_pick, "perf_can_month")
    lead = A("by_group", "lead_band", order=LEAD_LABELS)
    dep = A("by_group", "deposit")
    picks = []
    left, right = st.columns(2, gap="medium")
    with left:
        if len(lead) >= 2:
            a, b = lead.iloc[0], lead.iloc[-1]
            with chart_card("card_perf_lead", "Cancellation rate by booking lead time",
                            f"Bookings made <b>{b['group'].replace('Over', 'more than')}</b> ahead "
                            f"{L('cancelled', 'are likely to cancel')} <b>{b['cancel_rate']:.0%}</b> of the time, against "
                            f"<b>{a['cancel_rate']:.0%}</b> for bookings made <b>{a['group']}</b> ahead.", "risk"):
                picks.append(rate_bars(lead, LEAD_LABELS, column="lead_band", label="Lead time", key="perf_lead"))
    with right:
        if len(dep):
            nd_ = dep[dep["group"] == "No deposit"]
            worst_dep = dep.loc[dep["cancel_rate"].idxmax()]
            note = (f"Bookings with <b>no deposit</b> {L('cancelled', 'are likely to cancel')} "
                    f"<b>{nd_.iloc[0]['cancel_rate']:.0%}</b> of the time. " if len(nd_) else "")
            with chart_card("card_perf_dep", "Cancellation rate by deposit type",
                            note + f"The highest rate is for <b>{worst_dep['group'].lower()}</b> "
                                   f"(<b>{worst_dep['cancel_rate']:.0%}</b>), mostly group and agent business."):
                picks.append(rate_bars(dep, column="deposit", label="Deposit", key="perf_dep"))
    show_details(picks, "perf_can")
    st.caption("Each bar shows the share of bookings in that group that "
               + L(f"were cancelled (no-shows count as cancellations, {pct(s['no_show_rate'])} of bookings).",
                   "are flagged as likely to cancel."))

    def timing(year):
        x = by_arrival_year(d[d["cancel_days_before"].notna()], year)
        t_ = analytics.cancel_timing(x)
        return pd.DataFrame() if x.empty else pd.DataFrame({
            "Cancelled": t_["band"], "Cancellations": t_["cancellations"],
            "Share of cancellations %": t_["share"] * 100})

    can_tables = {"By month": months("can", "Cancellation rate"), "By lead time": groups("lead_band", "Lead time", order=LEAD_LABELS),
                  "By deposit": groups("deposit", "Deposit")}
    if not expected:
        can_tables["Cancellation timing"] = timing
    numbers_panel("num_can", can_tables, sorted(int(y) for y in d["year"].unique()), "HotelSight")



with tab_can:
    cancellations_tab()

# ------------------------------------------------------------------ channels and guests
@st.fragment
def channels_tab():
    seg = A("by_group", "segment")
    if len(seg):
        big = seg.iloc[0]
        rel = seg[seg["share"] >= .03]
        safest, riskiest = rel.loc[rel["cancel_rate"].idxmin()], rel.loc[rel["cancel_rate"].idxmax()]
        seg_pick = None
        left, right = st.columns([1, 1.25], gap="medium")
        with left:
            top_seg = seg.head(5).copy()
            if len(seg) > 5:
                top_seg.loc[len(top_seg)] = {"group": "Other", "bookings": seg["bookings"].iloc[5:].sum(),
                                             "share": seg["share"].iloc[5:].sum()}
            with chart_card("card_perf_donut", "Booking mix by channel",
                            f"<b>{big['group']}</b> brings the most bookings (<b>{big['share']:.0%}</b>)."):
                mix = alt.Chart(top_seg).mark_bar(color=BAR, cornerRadiusEnd=3, height={"band": .6}).encode(
                    y=alt.Y("group:N", sort=list(top_seg["group"]), title=None),
                    x=alt.X("share:Q", title="Share of bookings", axis=alt.Axis(format="%")),
                    tooltip=[alt.Tooltip("group:N", title="Channel"), alt.Tooltip("bookings:Q", format=","),
                             alt.Tooltip("share:Q", title="Share", format=".1%")])
                show_chart(base_chart((mix + mix.mark_text(align="left", dx=4, color=INK, fontSize=12, fontWeight=600)
                                       .encode(text=alt.Text("share:Q", format=".0%"))).properties(height=230)))
        with right:
            with chart_card("card_perf_seg", "Cancellation rate by channel",
                            f"<b>{safest['group']}</b> is the most reliable ({safest['cancel_rate']:.0%}), "
                            f"<b>{riskiest['group'].lower()}</b> the riskiest (<b>{riskiest['cancel_rate']:.0%}</b>).",
                            "risk"):
                seg_pick = rate_bars(rel, column="segment", label="Booking source", key="perf_seg")
        show_details([seg_pick], "perf_seg")

    names = get_countries()
    ct = A("by_group", "country", top=8)
    guest = A("by_group", "guest")
    country_pick, guest_pick = None, None
    left, right = st.columns(2, gap="medium")
    with left:
        if len(ct):
            ct["name"] = ct["group"].map(lambda c: names.get(c, c))
            first = ct.iloc[0]
            with chart_card("card_perf_country", "Bookings by guest country",
                            f"Most guests come from <b>{first['name']}</b> (<b>{first['share']:.0%}</b> of bookings)."):
                bars = alt.Chart(ct).mark_bar(color=STAY, cornerRadiusEnd=3, height={"band": .6}).encode(
                    y=alt.Y("name:N", sort=list(ct["name"]), title=None),
                    x=alt.X("bookings:Q", title="Bookings"),
                    tooltip=[alt.Tooltip("name:N", title="Country"), alt.Tooltip("bookings:Q", format=","),
                             alt.Tooltip("cancel_rate:Q", title=L("Cancelled", "Likely to cancel"), format=".1%")])
                country_pick = clickable_chart(bars, "name", f"perf_country_{mode}", height=max(150, 30 * len(ct)))
                st.caption(PICK_HINT)
    with right:
        if {"Returning guest", "First-time guest"} <= set(guest["group"]):
            g = guest.set_index("group")
            with chart_card("card_perf_guest", "Returning vs first-time guests",
                            f"Yes. Returning guests {L('cancelled', 'are likely to cancel')} "
                            f"<b>{g.loc['Returning guest', 'cancel_rate']:.0%}</b> of the time, first-time guests "
                            f"<b>{g.loc['First-time guest', 'cancel_rate']:.0%}</b>.", "good"):
                guest_pick = rate_bars(guest, height=110, column="guest", label="Guest", key="perf_guest")
    if country_pick:
        group_detail("country", "Country", ct.loc[ct["name"] == country_pick, "group"].iloc[0], list(ct["group"]),
                     "perf_country_group")
    show_details([guest_pick], "perf_guest")

    with st.expander("More detail: customer types and travel agents", icon=":material/expand_more:"):
        cust = A("by_group", "customer")
        if len(cust):
            worst_c = cust.loc[cust["cancel_rate"].idxmax()]
            with chart_card("card_perf_cust", "Cancellation rate by customer type",
                            f"<b>{worst_c['group']}</b> has the highest rate (<b>{worst_c['cancel_rate']:.0%}</b>).",
                            "risk"):
                show_details([rate_bars(cust, column="customer", label="Customer type", key="perf_cust")],
                             "perf_cust")
        if expected:
            st.caption("Travel agents are shown for the booking history dataset only, because saved predictions keep "
                       "only whether an agent was used, not which one.")
        else:
            ag = A("agents")
            if len(ag):
                worst_a = ag.loc[ag["cancel_rate"].idxmax()]
                with chart_card("card_perf_agents", "Travel agents by cancellation rate",
                                f"<b>{worst_a['group']}</b> cancels <b>{worst_a['cancel_rate']:.0%}</b> of its "
                                "bookings. Agents like this are candidates for stricter terms.", "risk"):
                    st.dataframe(pd.DataFrame({"Agent": ag["group"], "Bookings": ag["bookings"],
                                               "Cancelled": ag["cancel_rate"] * 100,
                                               f"Revenue lost ({code})": to_display(ag["revenue_lost"])}),
                                 hide_index=True, width="stretch", column_config={
                            "Cancelled": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100),
                            f"Revenue lost ({code})": st.column_config.NumberColumn(format="localized")})
                    st.caption("Agent IDs are anonymous in the dataset.")

    numbers_panel("num_mix", {"By booking source": groups("segment", "Booking source"),
                              "By country": groups("country", "Country", top=15, rename=names),
                              "By guest type": groups("guest", "Guest"),
                              "By customer type": groups("customer", "Customer type")},
                  sorted(int(y) for y in d["year"].unique()), "HotelSight",
                  note="Countries: the 15 largest, the rest grouped as Other.")



with tab_mix:
    channels_tab()

# ------------------------------------------------------------------ model value (booking history only)
if rest:
    with rest[0]:
        pop = st.segmented_control("Count", ["One copy per record", "Every record"], default="One copy per record",
                                   key="perf_value_pop", label_visibility="collapsed",
                                   help="One copy per record counts identical rows once, the more cautious result."
                                   ) or "One copy per record"
        v = analytics.model_value(d, one_copy=pop == "One copy per record")
        if v is None:
            st.info("No held-out test bookings fall in this selection. Choose a wider period.",
                    icon=":material/filter_alt_off:")
        else:
            takeaway(f"Had the hotel used HotelSight, it would have been warned about <b>{money_short(v['revenue_caught'])}"
                     f"</b> of the <b>{money_short(v['revenue_lost'])}</b> lost to cancellations "
                     f"(<b>{v['share_caught']:.0%}</b>), before the guests cancelled.", "good")
            k = kpis("perf_value", ["money_off", "savings", "percent", "notifications_off"],
                     {0: "coral", 3: "slate"})
            k[0].metric("Revenue actually lost", euros(v["revenue_lost"]), f"{v['cancellations']:,} cancellations",
                        **off, help="Room rate × nights of the test bookings that were really cancelled.")
            k[1].metric("Warned in advance", euros(v["revenue_caught"]), f"{v['caught_bookings']:,} bookings",
                        **off, help="Revenue of the cancelled bookings that the model had flagged as likely to "
                                    "cancel, so the hotel could have acted before the cancellation.")
            k[2].metric("Share of lost revenue caught", pct(v["share_caught"]), "of the revenue lost", **off)
            k[3].metric("False alarms", euros(v["false_alarm_revenue"]), f"{v['false_alarms']:,} guests still came",
                        **off, help="Bookings flagged as likely to cancel whose guests still arrived. Act gently on "
                                    "them, for example with a reconfirmation.")
            bm = v["by_month"]
            long = pd.concat([bm.assign(Series="Predicted to cancel", share=bm["predicted"]),
                              bm.assign(Series="Actually cancelled", share=bm["actual"])])
            gap = float((bm["predicted"] - bm["actual"]).abs().mean())
            with chart_card("card_value_month", "Predicted vs actual cancellation rate by month",
                            f"Yes. Month by month, the predicted and real cancellation rates stay close (on average "
                            f"<b>{gap * 100:.0f} points</b> apart).", "good"):
                show_chart(base_chart(alt.Chart(long).mark_line(point=True, strokeWidth=2.5).encode(
                    x=alt.X("yearmonth(month):O", title=None, axis=MONTH_AXIS),
                    y=alt.Y("share:Q", title="Share of bookings", axis=alt.Axis(format="%")),
                    color=alt.Color("Series:N", scale=alt.Scale(domain=["Predicted to cancel", "Actually cancelled"],
                                                                range=[CANCEL, INK]),
                                    legend=alt.Legend(orient="top", title=None)),
                    strokeDash=alt.StrokeDash("Series:N", scale=alt.Scale(
                        domain=["Predicted to cancel", "Actually cancelled"], range=[[1, 0], [5, 3]]), legend=None),
                    tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"), "Series:N",
                             alt.Tooltip("share:Q", title="Share", format=".1%"),
                             alt.Tooltip("bookings:Q", title="Test bookings")]).properties(height=240)))
            st.caption(f"Based on {v['bookings']:,} past bookings the model never saw in training. This shows what it "
                       "would have done, not a guarantee for future bookings.")
