"""Model evaluation – can the model be trusted? Model selection, sealed test results and sensitivity checks.
How accurate the saved predictions turned out to be is on the Prediction history page."""
import sys as _sys, pathlib as _pl  # make app/common.py importable however the page is launched
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))

import altair as alt
import pandas as pd
import streamlit as st

from common import (currency_code, excel_download, to_display, month_axis, night_axis, CANCEL, INK, base_chart, booking_history, chart_card, euros, kpis, load, money_short, nav_link,
                    page_header, pct, show_chart, takeaway)
from hotelsight import analytics
from evidence import render_selection, render_sensitivity, render_test

sel = load("selected")
page_header("The model", "Model evaluation",
            f"How {sel['model']} was chosen and how well it predicted cancellations on bookings it had never seen.")


def render_value():
    """The test results in money: how much of the revenue lost to cancellations the model would have warned about."""
    pop = st.segmented_control("Count", ["One copy per record", "Every record"], default="One copy per record",
                               key="eval_value_pop", label_visibility="collapsed",
                               help="One copy per record counts identical rows once, the more cautious result."
                               ) or "One copy per record"
    v = analytics.model_value(booking_history(), one_copy=pop == "One copy per record")
    if v is None:
        st.info("No held-out test bookings were found.", icon=":material/filter_alt_off:")
    else:
        takeaway(f"Had the hotel used HotelSight, it would have been warned about <b>{money_short(v['revenue_caught'])}"
                 f"</b> of the <b>{money_short(v['revenue_lost'])}</b> lost to cancellations "
                 f"(<b>{v['share_caught']:.0%}</b>), before the guests cancelled.", "good")
        k = kpis("eval_value", ["money_off", "savings", "percent", "notifications_off"],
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
        with chart_card("card_value_month", "Predicted vs actual cancellation rate by month, test bookings",
                        f"Yes. Month by month, the predicted and real cancellation rates stay close (on average "
                        f"<b>{gap * 100:.0f} points</b> apart).", "good"):
            show_chart(base_chart(alt.Chart(long).mark_line(point=True, strokeWidth=2.5).encode(
                x=alt.X("yearmonth(month):O", title=None, axis=month_axis(len(bm))),
                y=alt.Y("share:Q", title="Share of bookings", axis=alt.Axis(format="%")),
                color=alt.Color("Series:N", scale=alt.Scale(domain=["Predicted to cancel", "Actually cancelled"],
                                                            range=[CANCEL, INK]),
                                legend=alt.Legend(orient="top", title=None)),
                strokeDash=alt.StrokeDash("Series:N", scale=alt.Scale(
                    domain=["Predicted to cancel", "Actually cancelled"], range=[[1, 0], [5, 3]]), legend=None),
                tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"), "Series:N",
                         alt.Tooltip("share:Q", title="Share", format=".1%"),
                         alt.Tooltip("bookings:Q", title="Test bookings")]).properties(height=200)))
        st.caption(f"Based on {v['bookings']:,} past bookings the model never saw in training. This shows what it "
                   "would have done, not a guarantee for future bookings.")


def model_tables() -> dict:
    """Every result on this page as plain tables, for the Excel report."""
    code, t = currency_code(), load("test_metrics")
    pops = [("Every record", "repeated"), ("One copy per record", "one_copy")]
    metrics = pd.DataFrame([{"Test population": name, "Test bookings": t[k]["rows"], "F1-score": t[k]["f1"],
                             "Precision": t[k]["precision"], "Recall": t[k]["recall"], "Accuracy": t[k]["accuracy"],
                             "ROC AUC": t[k]["roc_auc"], "Threshold": t[k]["threshold"]} for name, k in pops])
    confusion = pd.DataFrame([{"Test population": name, "Actual": actual, "Predicted to stay": row[0],
                               "Predicted to cancel": row[1]}
                              for name, k in pops for actual, row in zip(["Stayed", "Cancelled"],
                                                                         t[k]["confusion_matrix"])])
    tables = {"Test results": metrics, "Confusion matrix": confusion,
              "Model selection": load("validation_comparison").drop(columns=["Settings"], errors="ignore"),
              "Model selection, one copy": load("validation_comparison_one_copy").drop(columns=["Settings"],
                                                                                       errors="ignore"),
              "All 12 configurations": load("trials"), "Sensitivity checks": load("sensitivity"),
              "Bootstrap differences": load("bootstrap")}
    for name, one in [("Value in money", True), ("Value in money, every record", False)]:
        v = analytics.model_value(booking_history(), one_copy=one)
        if v is None:
            continue
        tables[name] = pd.DataFrame([
            {"Measure": "Test bookings", "Value": v["bookings"]},
            {"Measure": f"Revenue actually lost ({code})", "Value": float(to_display(v["revenue_lost"]))},
            {"Measure": f"Warned in advance ({code})", "Value": float(to_display(v["revenue_caught"]))},
            {"Measure": "Share of lost revenue caught %", "Value": v["share_caught"] * 100},
            {"Measure": f"False alarms ({code})", "Value": float(to_display(v["false_alarm_revenue"]))},
            {"Measure": "False alarms (bookings)", "Value": v["false_alarms"]}])
        if one:
            bm = v["by_month"]
            tables["Predicted vs actual by month"] = pd.DataFrame({
                "Month": bm["month"].dt.strftime("%B %Y"), "Test bookings": bm["bookings"],
                "Predicted to cancel %": bm["predicted"] * 100, "Actually cancelled %": bm["actual"] * 100})
    return tables


off = {"delta_color": "off", "delta_arrow": "off", "border": True}
with st.container(horizontal=True, horizontal_alignment="right", key="eval_dl"):
    excel_download("Model evaluation", model_tables(), "eval", label="Excel report", width="content",
                   note="Results of the frozen experiment on the sealed test set (seed 42, threshold 0.50). "
                        "Every record counts identical rows each time; one copy per record counts them once, the "
                        "more cautious result.")
tab_test, tab_value, tab_sel, tab_sens = st.tabs(["Test results", "Value in money", "Model selection",
                                                  "Sensitivity checks"])
with tab_test:
    render_test()
with tab_value:
    render_value()
with tab_sel:
    render_selection()
with tab_sens:
    render_sensitivity()
nav_link("views/history.py", "See how accurate the saved predictions were", ":material/fact_check:")
