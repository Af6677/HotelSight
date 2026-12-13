"""Page 4 – global SHAP feature importance of the deployed model."""
import sys as _sys, pathlib as _pl  # make app/common.py importable however the page is launched
_sys.path.insert(0, str(_pl.Path(__file__).resolve().parents[1]))

import altair as alt
import pandas as pd
import streamlit as st

from common import (excel_download, card_title, INK, STAY, base_chart, diverging_bars, diverging_legend, friendly, get_countries, kpis, load, nav_link,
                    page_header, show_chart, takeaway)
from hotelsight.contract import CATEGORY_LABELS

summ = load("shap_summary")
page_header("The model", "What drives predictions",
            f"SHAP values from the deployed model on {summ['rows_repeated']:,} held-out test rows, in log-odds of "
            "cancellation. These are associations, not causes.")

imp = load("global_shap")


def shap_tables() -> dict:
    """The importance of every input and the effect of each of its values, for the Excel report."""
    names = get_countries()
    overall = pd.DataFrame({"Input": imp["input"].map(friendly),
                            "Average influence, repeated records": imp["mean_abs_shap_repeated"],
                            "Average influence, one copy per record": imp["mean_abs_shap_one_copy"]})
    overall = overall.sort_values("Average influence, repeated records", ascending=False)
    overall.insert(0, "Rank", range(1, len(overall) + 1))
    by = load("global_shap_by_value").sort_values(["input", "order"])
    value = [f"{names.get(v, v)} ({v})" if i == "country" else CATEGORY_LABELS.get(i, {}).get(v, v)
             for i, v in zip(by["input"], by["value"])]
    effect = pd.DataFrame({"Input": by["input"].map(friendly), "Value": value,
                           "Average contribution (log-odds)": by["mean_shap"], "Test rows": by["rows"]})
    return {"Overall importance": overall, "Effect of each value": effect}


top_l, top_r = st.columns([3, 1], vertical_alignment="bottom")
with top_l:
    pop = st.segmented_control("Test population", ["Repeated records", "One copy per record"],
                               default="Repeated records")
with top_r, st.container(horizontal=True, horizontal_alignment="right", key="shap_dl"):
    excel_download("What drives predictions", shap_tables(), "shap", label="Excel report", amounts=False, width="content",
                   note="SHAP values of the deployed model on the held-out test rows, in log-odds of cancellation. "
                        "A positive contribution raises the risk, a negative one lowers it. These are associations, "
                        "not causes.")
col = "mean_abs_shap_repeated" if pop != "One copy per record" else "mean_abs_shap_one_copy"
df = imp[["input", col]].rename(columns={col: "Mean |SHAP|"}).sort_values("Mean |SHAP|", ascending=False)
df["Input"] = df["input"].map(friendly)
df["label"] = df["Mean |SHAP|"].map(lambda v: f"{v:.2f}")
order = list(df["Input"])

top3 = [n.split(" (")[0].lower() for n in df["Input"].head(3)]
takeaway(f"In short: when it judges a reservation, the model looks most at <b>{top3[0]}</b>, <b>{top3[1]}</b> and "
         f"<b>{top3[2]}</b>. Pick a detail on the right to see which values raise or lower the risk.")
c = kpis("drivers", ["looks_one", "looks_two", "looks_3"])
for i, (_, r) in enumerate(df.head(3).iterrows()):
    c[i].metric(f"#{i + 1} most important", r["Input"].split(" (")[0], f"influence {r['Mean |SHAP|']:.2f}",
                delta_color="off", delta_arrow="off", border=True)

left, right = st.columns([1, 1], gap="medium")
with left.container(key="card_global", height="stretch"):
    st.html(card_title("Overall importance of each detail"))
    bars = alt.Chart(df).mark_bar(cornerRadiusEnd=4, color=STAY, height={"band": 0.66}).encode(
        y=alt.Y("Input:N", sort=order, title=None),
        x=alt.X("Mean |SHAP|:Q", title="Average influence on the risk score",
                scale=alt.Scale(domain=[0, 1.15 * float(df["Mean |SHAP|"].max())], nice=False)),   # room for labels
        tooltip=["Input", alt.Tooltip("Mean |SHAP|:Q", format=".3f")])
    text = alt.Chart(df).mark_text(align="left", dx=5, color=INK, fontSize=12).encode(
        y=alt.Y("Input:N", sort=order), x="Mean |SHAP|:Q", text="label:N")
    show_chart(base_chart((bars + text).properties(height=alt.Step(26))))
    st.caption("A longer bar means the detail changes the risk score more, up or down. Measured with SHAP "
               "(average absolute contribution, in log-odds).")

with right.container(key="card_byvalue", height="stretch"):
    st.html(card_title("Effect of each value on the risk"))
    by = load("global_shap_by_value")
    choice = st.selectbox("Input", list(df["input"]), format_func=friendly)
    sub = by[by["input"] == choice].sort_values("order").copy()
    countries = get_countries()

    def show(v):
        if choice in ("has_travel_agent", "company_booking", "is_repeated_guest"):
            return {"1.0": "Yes", "0.0": "No"}.get(v, v)
        if choice == "country":
            return f"{countries.get(v, v)} ({v})"
        return CATEGORY_LABELS.get(choice, {}).get(v, v)

    sub["Value"] = sub["value"].map(show)
    sub["Mean SHAP"] = sub["mean_shap"]
    sub["Test rows"] = sub["rows"]
    diverging_legend()
    show_chart(diverging_bars(sub, "Value", "Mean SHAP", "Average contribution (log-odds)",
                                   ["Value:N", alt.Tooltip("Mean SHAP:Q", format="+.3f"),
                                    alt.Tooltip("Test rows:Q", format=",")]))
    st.caption("Categories show the 12 most frequent values; numbers are split into equal-count bands. "
               "These are associations learned from historical records (for example, parking requests go with "
               "lower predicted risk). They are not evidence that changing an input would change the outcome.")

nav_link("views/predict.py", "See the reasons for one reservation in Check a reservation", ":material/event_available:")
