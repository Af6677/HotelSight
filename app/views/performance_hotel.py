"""Actual performance – how the two hotels performed in the historical bookings (descriptive, looks back)."""
import sys as _sys, pathlib as _pl  # make app/common.py importable however the page is launched
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))

import altair as alt
import pandas as pd
import streamlit as st

from common import (ALL_MONTHS, ALL_PROPERTIES, ALL_YEARS, history_filters, exporting, month_axis, night_axis, data_stamp, BAR, CANCEL, DATA_HISTORY, INK, PICK_HINT, SECOND, SEQ, STAY, base_chart,
                    booking_history, chart_card, clickable_chart, currency_code, dash, details, euros, get_countries, icon,
                    kpis, money_short, money_view, numbers_panel, PAL, page_header, pct,
                    section, styled,
                    show_chart, takeaway, to_display, page_report, page_report_slot, report_rows, findings_rows, month_year_table)
from hotelsight import analytics
from hotelsight.insights import LEAD_LABELS

ALL = "All"


def bookings() -> pd.DataFrame:
    return booking_history()


@st.cache_data(show_spinner=False)
def nights_sold() -> pd.DataFrame:
    return analytics.rooms_sold_by_night(bookings())


page_header("Historical analysis", "Actual performance",
            "Revenue, demand and cancellations of the 2015–2017 bookings, with their real outcomes. The same "
            "analysis for your current bookings, with predicted outcomes, is on Expected performance.")
data_stamp(mode=DATA_HISTORY)



d_all = bookings()
st.caption("Both hotels, July 2015 to August 2017. What the model would have caught on these bookings is on "
           "Model evaluation.")
code = currency_code()

d, d_h, hotel, year, month = history_filters(d_all, "perf")
# the rest of the page uses ALL for "not chosen"
hotel = ALL if hotel == ALL_PROPERTIES else hotel
year = ALL if year == ALL_YEARS else year
month = ALL if month == ALL_MONTHS else month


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
    return _history_analysis(fn, hotel, year, month, args, tuple(sorted(kwargs.items())))
if d.empty:
    st.warning("There are no reservations for this property and period. Try another month or year.",
               icon=":material/filter_alt_off:")
    st.stop()
prev = None
if year != ALL:                                      # same months one year earlier, for a fair comparison
    months = d["arrival"].dt.month.unique()
    p = d_h[(d_h["year"] == year - 1) & d_h["arrival"].dt.month.isin(months)]
    # compare only when the year before has every one of these months (the data start in July 2015)
    prev = analytics.summary(p) if len(p) and set(p["arrival"].dt.month.unique()) == set(months) else None
s = analytics.summary(d)


def change(now, before, kind="pct"):
    if prev is None or before is None or before != before or before == 0:
        return None
    if kind == "pts":
        return f"{(now - before) * 100:+.1f} pts vs last year"
    return f"{(now - before) / before:+.1%} vs last year"


off = {"delta_color": "off", "delta_arrow": "off", "border": True}
head_l, head_r = st.columns([3, 1.3], vertical_alignment="bottom")
with head_l:
    section("Performance summary",
            "Compared with the same months a year earlier" if prev else
            "Stayed bookings for revenue, all bookings for cancellations. No comparison with a year earlier, "
            "because the dataset does not have these months then (it starts in July 2015)" if year != ALL else
            "Stayed bookings for revenue, all bookings for cancellations. Pick an arrival year to compare it with "
            "a year earlier")
with head_r:
    report_slot = page_report_slot()          # the Excel report button, filled in at the end of the page
k = kpis("perf_a", ["payments", "sell", "bed", "event_available"])
k[0].metric("Room revenue", euros(s["room_revenue"]), change(s["room_revenue"], prev and prev["room_revenue"]),
            border=True, help="Room rate × nights of the bookings that stayed (checked out).")
k[1].metric("Average daily rate (ADR)", euros(s["adr"]), change(s["adr"], prev and prev["adr"]), border=True,
            help="Room revenue divided by rooms sold.")
k[2].metric("Rooms sold", f"{int(s['rooms_sold']):,}", change(s["rooms_sold"], prev and prev["rooms_sold"]),
            border=True, help="Room nights of the bookings that stayed.")
k[3].metric("Bookings", f"{s['bookings']:,}", change(s["bookings"], prev and prev["bookings"]), border=True,
            help="All bookings with an arrival in this period, including cancelled ones.")
k = kpis("perf_b", ["event_busy", "money_off", "nights_stay", "schedule"], {0: "coral", 1: "coral"})
k[0].metric("Cancellation rate", pct(s["cancel_rate"]), change(s["cancel_rate"], prev and prev["cancel_rate"], "pts"),
            delta_color="inverse", border=True,
            help="Cancelled and no-show bookings as a share of all bookings.")
k[1].metric("Revenue lost to cancellations", euros(s["revenue_lost"]),
            change(s["revenue_lost"], prev and prev["revenue_lost"]), delta_color="inverse", border=True,
            help="Booked room value (room rate × nights) of cancelled and no-show bookings.")
k[2].metric("Average length of stay", f"{s['avg_stay']:.1f} nights",
            f"no-shows {pct(s['no_show_rate'])}", **off)
k[3].metric("Average booking lead time", f"{s['avg_lead']:.0f} days", "booked before arrival", **off)

tab_find, tab_rev, tab_can, tab_mix = st.tabs(["Key findings", "Revenue", "Cancellations", "Channels and guests"])
BEST, OTHER = "Highlighted", "Other"


STATUS = {"Check-Out": "Stayed", "Canceled": "Cancelled", "No-Show": "No-show"}


def group_table(df, label):
    """A by_group() table as the manager reads it: how many, how risky and how much money, nothing more."""
    if df is None or df.empty:
        return pd.DataFrame()
    return pd.DataFrame({label: df["group"], "Bookings": df["bookings"], "Share of bookings %": df["share"] * 100,
                         "Cancelled": df["cancelled"],
                         f"{'Cancelled'} %": df["cancel_rate"] * 100,
                         f"{'Room revenue'} ({code})": to_display(df["room_revenue"]),
                         f"{'Revenue lost'} ({code})": to_display(df["revenue_lost"])})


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
    """A row per month and a Total row, every measure side by side. Months always carry their year, so the Excel
    report writes them as real dates that Excel's Date Filters can use."""
    t = totals(df)
    total = pd.DataFrame([{"month": pd.NaT, **t, "revenue_growth": float("nan")}])
    x = pd.concat([df[list(total.columns)], total], ignore_index=True)
    return pd.DataFrame({
        "Month": list(df["month"].dt.strftime("%B %Y")) + ["Total"],
        "Bookings": x["bookings"],
        "Cancelled": x["cancelled"],
        f"{'Cancelled'} %": x["cancel_rate"] * 100, "Rooms sold": x["rooms_sold"],
        f"ADR ({code})": to_display(x["adr"]),
        f"{'Room revenue'} ({code})": to_display(x["room_revenue"]),
        f"{'Revenue lost'} ({code})": to_display(x["revenue_lost"]),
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
        if year is None and mdf["month"].dt.year.nunique() > 1 and not exporting():   # Excel: every month as a row
            measure = st.segmented_control("Measure", list(MEASURES), default=default,
                                           key=f"num_measure_{key}", label_visibility="collapsed") or default
            st.caption("Months down, years across. A dash means no arrivals in that month in the data"
                       + " (it runs from July 2015 to August 2017, so 2015 and 2017 are part years)"
                       + ". The change on the Total row compares only the months both years have.")
            return year_by_year(mdf, measure)
        return month_rows(mdf if year is None else mdf[mdf["month"].dt.year == year])
    return build


def bookings_detail(rows, key, compare=None):
    """What sits behind a clicked bar: its headline figures and every booking in it, with a download."""
    t = analytics.summary(rows)
    m = kpis(f"drill_{key}", ["receipt_long", "event_busy", "payments", "money_off"], {1: "coral", 3: "coral"})
    m[0].metric("Bookings", f"{t['bookings']:,}", f"{int(t['rooms_sold']):,} room nights {'sold'}",
                **off)
    m[1].metric("Cancellation rate", pct(t["cancel_rate"]),
                f"{(t['cancel_rate'] - compare) * 100:+.1f} pts vs all" if compare is not None else None,
                delta_color="inverse", border=True)
    m[2].metric("Room revenue", euros(t["room_revenue"]),
                f"ADR {euros(t['adr'])}" if t["adr"] == t["adr"] else "No stays", **off)
    m[3].metric("Revenue lost", euros(t["revenue_lost"]), "room rate × nights", **off)
    r = rows.sort_values("arrival")
    cols = {"Arrival": r["arrival"].dt.strftime("%d %b %Y"), "Property": r["hotel"]}
    cols.update({"Result": r["status"].replace(STATUS), "Nights": r["nights"],
                 "Room rate (EUR)": r["adr"], "Stay value (EUR)": r["value"], "Lead time (days)": r["lead_time"],
                 "Deposit": r["deposit"], "Booking source": r["segment"], "Customer type": r["customer"],
                 "Country": r["country"], "Guest": r["guest"]})
    table = pd.DataFrame(cols)
    view, cfg = money_view(table, ["Room rate (EUR)", "Stay value (EUR)"])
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
                       f"{pct(b['cancel_rate'])} {'cancelled'}, {b['bookings']:,} bookings.")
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
        x=alt.X("cancel_rate:Q", title="Cancelled", axis=alt.Axis(format="%", tickCount=5),
                scale=alt.Scale(domain=[0, 1])),
        tooltip=[alt.Tooltip("group:N", title="Group"), alt.Tooltip("bookings:Q", title="Bookings", format=","),
                 alt.Tooltip("cancelled:Q", title="Cancelled", format=","),
                 alt.Tooltip("cancel_rate:Q", title="Cancellation rate", format=".1%"),
                 alt.Tooltip("lost:Q", title=f"{'Revenue lost'} ({code})", format=",.0f")])
    text = bars.mark_text(align="left", dx=4, color=INK, fontSize=12.5, fontWeight=600).encode(
        text=alt.Text("cancel_rate:Q", format=".0%"))
    if column is None:
        show_chart(base_chart((bars + text).properties(height=height or max(120, 36 * len(df)))))
        return None
    value = clickable_chart(bars, "group", f"perf_{key}", [text], height=height or max(120, 36 * len(df)))
    st.caption(PICK_HINT)
    return (column, label, value, list(df["group"])) if value else None


def show_details(picks, key):
    for i, p in enumerate(x for x in picks if x):
        group_detail(*p, f"{key}_{i}")


# ------------------------------------------------------------------ key findings (first: the plain summary)
TONE = {"risk": ("warning", "hs-find risk"), "good": ("thumb_up", "hs-find good"), "info": ("insights", "hs-find")}
@st.fragment
def findings_tab():
    f = A("findings")
    st.caption("What the bookings in the filters above say, in plain words, with a suggested action for each. "
                 "These are patterns in past data, not proven causes.")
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



with tab_find:
    findings_tab()

# ------------------------------------------------------------------ revenue
MONTH_NAMES = [pd.Timestamp(2000, i, 1).strftime("%b") for i in range(1, 13)]


def year_on_year():
    """Room revenue of one year against the year before, month by month, for the property in the filters.

    The year is the arrival year in the filters, or the latest year in the data. The total compares only the
    months both years have, because the data starts in July 2015 and ends in August 2017. A click on a point opens
    that month's bookings (the returned month key, or None)."""
    mm = analytics.monthly(d_h)
    if mm.empty:
        return
    mm = mm.assign(Y=mm["month"].dt.year, M=mm["month"].dt.month)
    years_ = sorted(int(y) for y in mm["Y"].unique())
    this = year if year != ALL and year in years_ else years_[-1]
    last = this - 1
    if last not in years_:
        return
    both = sorted(set(mm.loc[mm["Y"] == this, "M"]) & set(mm.loc[mm["Y"] == last, "M"]))
    a = mm.loc[(mm["Y"] == this) & mm["M"].isin(both), "room_revenue"].sum()
    b = mm.loc[(mm["Y"] == last) & mm["M"].isin(both), "room_revenue"].sum()
    span = MONTH_NAMES[both[0] - 1] + (f"–{MONTH_NAMES[both[-1] - 1]}" if len(both) > 1 else "")
    answer = (f"<b>{span} {this}</b> earned <b>{money_short(a)}</b>, <b>{(a - b) / b:+.1%}</b> against the same "
              f"months of {last} ({money_short(b)})." if both and b else None)
    t = mm[mm["Y"].isin([last, this])].assign(series=lambda x: x["Y"].astype(str),
                                              mon=lambda x: x["M"].map(lambda i: MONTH_NAMES[i - 1]),
                                              rev=lambda x: to_display(x["room_revenue"]),
                                              mkey=lambda x: x["month"].dt.strftime("%Y-%m-%d"))
    with chart_card("card_perf_yoy", "Room revenue, this year against last year", answer):
        dom = [str(last), str(this)]
        line = alt.Chart(t).mark_line(point={"size": 45, "filled": True}, strokeWidth=2.5).encode(
            x=alt.X("mon:O", sort=MONTH_NAMES, scale=alt.Scale(domain=MONTH_NAMES), title=None,
                    axis=alt.Axis(labelAngle=0)),
            y=alt.Y("rev:Q", title=f"Room revenue ({code})", axis=alt.Axis(format="~s")),
            color=alt.Color("series:N", scale=alt.Scale(domain=dom, range=["#98A2B3", STAY]),
                            legend=alt.Legend(orient="top", title=None)),
            strokeDash=alt.StrokeDash("series:N", scale=alt.Scale(domain=dom, range=[[5, 4], [1, 0]]), legend=None),
            tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"),
                     alt.Tooltip("rev:Q", title=f"Room revenue ({code})", format=",.0f"),
                     alt.Tooltip("revenue_growth:Q", title="vs same month last year", format="+.1%")])
        pick = clickable_chart(line, "mkey", "perf_yoy", height=170)
        st.caption(f"Solid line {this}, dashed line {last}, for the property in the filters. Hotels plan against "
                   "the same month last year. The total compares only the months both years have. "
                   "Click a point to open that month's bookings.")
    return pick


@st.fragment
def revenue_tab():
    yoy_pick = year_on_year()
    if yoy_pick:
        month_detail(yoy_pick, "perf_yoy_month")
    m = analytics.monthly(period(d_h, year) if month == ALL else d_h if year == ALL else d_h[d_h["year"] == year])
    m = m.assign(rev=to_display(m["room_revenue"]), adr_d=to_display(m["adr"]),
                 mkey=m["month"].dt.strftime("%Y-%m-%d"))
    rev_pick = None
    if len(m):
        best, worst = m.loc[m["room_revenue"].idxmax()], m.loc[m["room_revenue"].idxmin()]
        if m["adr"].notna().any():
            hi, lo = m.loc[m["adr"].idxmax()], m.loc[m["adr"].idxmin()]
            adr_answer = (f"Rooms were most expensive in <b>{hi['month']:%B %Y}</b> (<b>{euros(hi['adr'])}</b> a night) "
                          f"and cheapest in <b>{lo['month']:%B %Y}</b> ({euros(lo['adr'])}).")
        else:                       # every booking in the selection was cancelled, so no room was sold
            adr_answer = "No booking in this selection stayed, so there is no average daily rate."
        m["tag"] = (m["month"] == best["month"]).map({True: BEST, False: OTHER})
        left, right = st.columns(2, gap="medium")
        with left:
            with chart_card("card_perf_rev", "Room revenue by month",
                            f"<b>{best['month']:%B %Y}</b> brought the most room revenue "
                            f"(<b>{money_short(best['room_revenue'])}</b>), <b>{worst['month']:%B %Y}</b> the least "
                            f"({money_short(worst['room_revenue'])})."):
                rev_pick = clickable_chart(alt.Chart(m).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
                    x=alt.X("yearmonth(month):O", title=None, axis=month_axis(len(m))),
                    y=alt.Y("rev:Q", title=f"{'Room revenue'} ({code})",
                            axis=alt.Axis(format="~s")),
                    color=alt.Color("tag:N", scale=alt.Scale(domain=[BEST, OTHER], range=["#1E40AF", "#93B4EA"]),
                                    legend=None),
                    tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"),
                             alt.Tooltip("rev:Q", title=f"Room revenue ({code})", format=",.0f"),
                             alt.Tooltip("revenue_growth:Q", title="vs same month last year", format="+.1%"),
                             alt.Tooltip("rooms_sold:Q", title="Rooms sold", format=",")]),
                    "mkey", "perf_rev", height=200)
                st.caption("Darker bar: the best month. Hover a bar for the change against the same month last year. "
                           + PICK_HINT)
        with right:
            with chart_card("card_perf_adr", "Average daily rate by month", adr_answer):
                show_chart(base_chart(alt.Chart(m).mark_line(point=True, color=BAR, strokeWidth=2.5).encode(
                    x=alt.X("yearmonth(month):O", title=None, axis=month_axis(len(m))),
                    y=alt.Y("adr_d:Q", title=f"Average price per night ({code})"),
                    tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"),
                             alt.Tooltip("adr_d:Q", title=f"Average price per night ({code})", format=",.2f")])
                    .properties(height=200)))
                st.caption("This is the average daily rate (ADR): room revenue divided by rooms sold. Its numbers are "
                           "in 'See all the numbers in this tab' below (By month, ADR).")
        if rev_pick:
            month_detail(rev_pick, "perf_rev_month")

    with st.expander("More detail: busiest nights, when bookings are made and length of stay",
                     icon=":material/expand_more:"):
        n = nights_sold()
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
                            f"rooms</b> {'sold'}. Plan staff and prices for nights like this."):
                show_chart(base_chart(alt.Chart(nd).mark_area(color=STAY, opacity=.3, line={"color": STAY}).encode(
                    x=alt.X("night:T", title=None, axis=night_axis(len(nd))),
                    y=alt.Y("rooms:Q", title="Rooms sold"),
                    tooltip=[alt.Tooltip("night:T", title="Night", format="%a %d %b %Y"),
                             alt.Tooltip("rooms:Q", title="Rooms")]).properties(height=200)))
        pk = A("pickup")
        if len(pk):
            top_pk = pk.loc[pk["bookings"].idxmax()]
            keep_l, lost_l = "Kept", "Later cancelled"
            long = pd.concat([pk.assign(Series=keep_l, count=pk["bookings"] - pk["cancelled"]),
                              pk.assign(Series=lost_l, count=pk["cancelled"])])
            with chart_card("card_perf_pickup", "Booking pickup by month booked",
                            f"Most bookings were made in <b>{top_pk['made']:%B %Y}</b> "
                            f"({int(top_pk['bookings']):,}), and <b>{top_pk['cancelled'] / top_pk['bookings']:.0%}</b> "
                            f"of those were {'later cancelled'}."):
                show_chart(base_chart(alt.Chart(long).mark_bar().encode(
                    x=alt.X("yearmonth(made):O", title="Month the booking was made", axis=month_axis(long["made"].nunique())),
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
                stay_pick = clickable_chart(bars, "group", "perf_stay", [labels], height=200)
                st.caption(PICK_HINT)
            if stay_pick:
                group_detail("stay_band", "Length of stay", stay_pick, list(ls["group"]), "perf_stay_group")

    report = analytics.monthly(d)
    if len(report):
        st.download_button("Download the monthly performance report (CSV)",
                           report.rename(columns={"month": "Month", "bookings": "Bookings", "cancelled": "Cancelled",
                                                  "cancel_rate": "Cancellation rate", "room_revenue": "Room revenue (EUR)",
                                                  "rooms_sold": "Rooms sold", "adr": "ADR (EUR)",
                                                  "revenue_lost": "Revenue lost (EUR)",
                                                  "revenue_last_year": "Room revenue same month last year (EUR)",
                                                  "revenue_growth": "Revenue growth"})
                           .assign(Month=lambda x: x["Month"].dt.strftime("%Y-%m")).round(4)
                           .to_csv(index=False).encode("utf-8-sig"),
                           file_name="HotelSight_monthly_performance.csv", mime="text/csv",
                           icon=":material/download:", key="perf_dl")

    def stays(year):
        g = analytics.by_group(by_arrival_year(d[d["stayed"] == 1], year), "stay_band", order=analytics.STAY_LABELS)
        return pd.DataFrame() if g.empty else pd.DataFrame({
            "Length of stay": g["group"], "Stays": g["bookings"], "Share of stays %": g["share"] * 100,
            f"{'Room revenue'} ({code})": to_display(g["room_revenue"])})

    def pickup(year):
        k_, l_ = "Kept", "Later cancelled"
        x = analytics.pickup(by_arrival_year(d, year))
        return pd.DataFrame({"Month booked": x["made"].dt.strftime("%B %Y"), "Bookings made": x["bookings"],
                             k_: x["bookings"] - x["cancelled"], l_: x["cancelled"],
                             f"{l_} %": x["cancelled"] / x["bookings"] * 100})

    def busiest(year):
        x = nights_sold()
        x = x if hotel == ALL else x[x["hotel"] == hotel]
        x = x[x["night"].dt.year.isin(d["year"].unique() if year is None else [year])]
        if month != ALL:
            x = x[x["night"].dt.month == month]
        x = x.groupby("night", as_index=False)["rooms"].sum().nlargest(31, "rooms")
        return pd.DataFrame({"Night": x["night"].dt.strftime("%a %d %b %Y"),
                             "Rooms sold": x["rooms"]})

    numbers_panel("num_rev", {"By month": months("rev"), "Length of stay": stays, "Booking pickup": pickup,
                              "Busiest nights": busiest},
                  sorted(int(y) for y in d["year"].unique()), "HotelSight",
                  note="Pick a table and a year. Busiest nights lists the 31 busiest nights, busiest first.",
                  title="Actual performance - Revenue", section="Revenue")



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
            with chart_card("card_perf_cmonth", "Cancellation rate by month",
                            f"<b>{top_m['month']:%B %Y}</b> had the highest rate (<b>{top_m['cancel_rate']:.0%}</b>), "
                            f"<b>{low_m['month']:%B %Y}</b> the lowest ({low_m['cancel_rate']:.0%}).", "risk"):
                can_pick = clickable_chart(alt.Chart(mm).mark_line(point={"size": 70, "filled": True}, color=BAR,
                                                                   strokeWidth=2.5).encode(
                    x=alt.X("yearmonth(month):O", title=None, axis=month_axis(len(mm))),
                    y=alt.Y("cancel_rate:Q", title="Bookings cancelled",
                            axis=alt.Axis(format="%")),
                    tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"),
                             alt.Tooltip("cancelled:Q", title="Cancelled", format=","),
                             alt.Tooltip("cancel_rate:Q", title="Cancellation rate",
                                         format=".1%"),
                             alt.Tooltip("lost:Q", title=f"{'Revenue lost'} ({code})",
                                         format=",.0f"),
                             alt.Tooltip("bookings:Q", title="Bookings", format=",")]), "mkey",
                    "perf_cmonth", height=190)
                st.caption(PICK_HINT.replace("a bar", "a point"))
    with right:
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
                show_chart(base_chart((bars + labels).properties(height=190)))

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
                            f"{'cancelled'} <b>{b['cancel_rate']:.0%}</b> of the time, against "
                            f"<b>{a['cancel_rate']:.0%}</b> for bookings made <b>{a['group']}</b> ahead.", "risk"):
                picks.append(rate_bars(lead, LEAD_LABELS, column="lead_band", label="Lead time", key="perf_lead"))
    with right:
        if len(dep):
            nd_ = dep[dep["group"] == "No deposit"]
            worst_dep = dep.loc[dep["cancel_rate"].idxmax()]
            note = (f"Bookings with <b>no deposit</b> {'cancelled'} "
                    f"<b>{nd_.iloc[0]['cancel_rate']:.0%}</b> of the time. " if len(nd_) else "")
            with chart_card("card_perf_dep", "Cancellation rate by deposit type",
                            note + f"The highest rate is for <b>{worst_dep['group'].lower()}</b> "
                                   f"(<b>{worst_dep['cancel_rate']:.0%}</b>), mostly group and agent business."):
                picks.append(rate_bars(dep, column="deposit", label="Deposit", key="perf_dep"))
    show_details(picks, "perf_can")
    st.caption("Each bar shows the share of bookings in that group that "
               + f"were cancelled (no-shows count as cancellations, {pct(s['no_show_rate'])} of bookings).")

    def timing(year):
        x = by_arrival_year(d[d["cancel_days_before"].notna()], year)
        t_ = analytics.cancel_timing(x)
        return pd.DataFrame() if x.empty else pd.DataFrame({
            "Cancelled": t_["band"], "Cancellations": t_["cancellations"],
            "Share of cancellations %": t_["share"] * 100})

    can_tables = {"By month": months("can", "Cancellation rate"), "By lead time": groups("lead_band", "Lead time", order=LEAD_LABELS),
                  "By deposit": groups("deposit", "Deposit")}
    can_tables["Cancellation timing"] = timing
    numbers_panel("num_can", can_tables, sorted(int(y) for y in d["year"].unique()), "HotelSight",
                  title="Actual performance - Cancellations", section="Cancellations")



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
        left, right = st.columns(2, gap="medium")
        with left:
            top_seg = seg.head(5).copy()
            if len(seg) > 5:
                top_seg.loc[len(top_seg)] = {"group": "Other", "bookings": seg["bookings"].iloc[5:].sum(),
                                             "share": seg["share"].iloc[5:].sum()}
            with chart_card("card_perf_donut", "Booking mix by channel",
                            f"<b>{big['group']}</b> brings the most bookings (<b>{big['share']:.0%}</b>)."):
                mix = alt.Chart(top_seg).mark_bar(color=BAR, cornerRadiusEnd=3, height={"band": .6}).encode(
                    y=alt.Y("group:N", sort=list(top_seg["group"]), title=None),
                    x=alt.X("share:Q", title="Share of bookings", axis=alt.Axis(format="%", tickCount=5),   # room for the labels
                            scale=alt.Scale(domain=[0, float(top_seg["share"].max()) * 1.15], nice=False)),
                    tooltip=[alt.Tooltip("group:N", title="Channel"), alt.Tooltip("bookings:Q", format=","),
                             alt.Tooltip("share:Q", title="Share", format=".1%")])
                show_chart(base_chart((mix + mix.mark_text(align="left", dx=4, color=INK, fontSize=12, fontWeight=600)
                                       .encode(text=alt.Text("share:Q", format=".0%"))).properties(height=190)))
        with right:
            with chart_card("card_perf_seg", "Cancellation rate by channel",
                            f"<b>{safest['group']}</b> is the most reliable ({safest['cancel_rate']:.0%}), "
                            f"<b>{riskiest['group'].lower()}</b> the riskiest (<b>{riskiest['cancel_rate']:.0%}</b>).",
                            "risk"):
                seg_pick = rate_bars(rel, column="segment", label="Booking source", key="perf_seg")
        lost_all = seg["revenue_lost"].sum()
        top_lost = seg.loc[seg["revenue_lost"].idxmax()]
        with chart_card("card_perf_chan_table", "Channel performance",
                        f"<b>{top_lost['group']}</b> lost the most revenue to cancellations "
                        f"(<b>{money_short(top_lost['revenue_lost'])}</b>, {top_lost['revenue_lost'] / lost_all:.0%} "
                        "of all revenue lost)." if lost_all else None, "risk"):
            table = pd.DataFrame({
                "Channel": seg["group"], "Bookings": seg["bookings"], "Share of bookings": seg["share"] * 100,
                "Cancelled": seg["cancel_rate"] * 100,                   # no stay means no rate: a dash, not 'None'
                f"ADR ({code})": to_display(seg["adr"]).map(lambda v: "–" if v != v else f"{v:,.2f}"),
                f"Room revenue ({code})": to_display(seg["room_revenue"]).round(0),
                f"Revenue lost ({code})": to_display(seg["revenue_lost"]).round(0)})
            st.dataframe(table, hide_index=True, width="stretch", column_config={
                    "Bookings": st.column_config.NumberColumn(format="localized"),
                    "Share of bookings": st.column_config.ProgressColumn(format="%.0f%%", min_value=0, max_value=100),
                    "Cancelled": st.column_config.ProgressColumn(format="%.1f%%", min_value=0, max_value=100),
                    f"ADR ({code})": st.column_config.TextColumn(alignment="right"),
                    f"Room revenue ({code})": st.column_config.NumberColumn(format="localized"),
                    f"Revenue lost ({code})": st.column_config.NumberColumn(format="localized")})
            st.caption("Every booking source in the filters. Room revenue counts stayed bookings, revenue lost "
                       "counts cancelled and no-show bookings, and ADR is room revenue divided by rooms sold.")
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
                             alt.Tooltip("cancelled:Q", title="Cancelled", format=","),
                             alt.Tooltip("cancel_rate:Q", title="Cancellation rate",
                                         format=".1%")])
                country_pick = clickable_chart(bars, "name", "perf_country", height=max(150, 30 * len(ct)))
                st.caption(PICK_HINT)
    with right:
        if {"Returning guest", "First-time guest"} <= set(guest["group"]):
            g = guest.set_index("group")
            with chart_card("card_perf_guest", "Returning vs first-time guests",
                            f"Yes. Returning guests {'cancelled'} "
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
                  note="Countries: the 15 largest, the rest grouped as Other.",
                  title="Actual performance - Channels and guests", section="Channels and guests")



with tab_mix:
    channels_tab()

# ------------------------------------------------------------------ the page's Excel report (needs every tab's tables)
def revenue_by_year():
    """One row per arrival year: bookings, cancellations, rooms sold, ADR, room revenue and revenue lost."""
    rows = []
    for y in sorted(int(v) for v in d["year"].dropna().unique()):
        t = analytics.summary(d[d["year"] == y])
        rows.append({"Arrival year": str(y), "Bookings": t["bookings"], "Cancelled": t["cancelled"],
                     "Cancelled %": t["cancel_rate"] * 100, "Rooms sold": int(t["rooms_sold"]),
                     f"ADR ({code})": float(to_display(t["adr"])),
                     f"Room revenue ({code})": float(to_display(t["room_revenue"])),
                     f"Revenue lost ({code})": float(to_display(t["revenue_lost"]))})
    out = pd.DataFrame(rows)
    out.attrs["describe"] = ("Room revenue of each arrival year. The data runs from July 2015 to August 2017, so "
                             "2015 and 2017 are part years.")
    return out


_monthly = A("monthly")
page_report(
    report_slot, "Actual performance", "perf_report",
    report_rows([
        ("Room revenue", s["room_revenue"], change(s["room_revenue"], prev and prev["room_revenue"]) or
         "room rate × nights of the bookings that stayed", "money"),
        ("Average daily rate (ADR)", s["adr"], change(s["adr"], prev and prev["adr"]) or
         "room revenue divided by rooms sold", "money2"),
        ("Rooms sold", int(s["rooms_sold"]), change(s["rooms_sold"], prev and prev["rooms_sold"]) or
         "room nights of the bookings that stayed", "int"),
        ("Bookings", s["bookings"], change(s["bookings"], prev and prev["bookings"]) or
         "all bookings, including cancelled ones", "int"),
        ("Cancellation rate", s["cancel_rate"], change(s["cancel_rate"], prev and prev["cancel_rate"], "pts") or
         "cancelled and no-show bookings as a share of all bookings", "pct"),
        ("Revenue lost to cancellations", s["revenue_lost"],
         change(s["revenue_lost"], prev and prev["revenue_lost"]) or "booked room value of cancelled and no-show bookings",
         "money"),
        ("Average length of stay", s["avg_stay"], f"no-shows {pct(s['no_show_rate'])}", "nights"),
        ("Average booking lead time", s["avg_lead"], "booked before arrival", "days")]),
    findings_rows(A("findings")),
    subtitle=" · ".join(["Both hotels" if hotel == ALL else hotel, "All years" if year == ALL else str(year),
                         "All months" if month == ALL else pd.Timestamp(2000, month, 1).strftime("%B")]),
    note="Real outcomes of the past bookings (July 2015 to August 2017) in the page filters. Room revenue counts the "
         "bookings that stayed. The findings are patterns in past data, not proven causes.",
    years={"Revenue by year": revenue_by_year(),
           "Revenue by month and year": month_year_table(_monthly["month"], _monthly["room_revenue"], "Room revenue")
           if len(_monthly) else pd.DataFrame()})
