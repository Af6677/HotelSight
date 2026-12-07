"""Hotel insights: weekly figures, breakdowns, bands, reasons and the outcome check, on a small known history."""
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from hotelsight import history, insights

APP = Path(__file__).resolve().parents[1] / "app"


def _entry(ref, arrival, prob, lead, deposit="No Deposit", segment="Online TA", rate=100.0, nights=2,
           reason="Deposit type: No deposit", actual=None):
    rec = {"adr": rate, "stays_in_weekend_nights": 0, "stays_in_week_nights": nights, "lead_time": lead,
           "deposit_type": deposit, "market_segment": segment, "customer_type": "Transient", "country": "PRT",
           "hotel": "City Hotel"}
    return {"reference": ref, "hotel": "City Hotel", "arrival": arrival, "probability": prob,
            "top_raising": reason if prob >= 0.5 else "", "record": rec, "actual": actual}


@pytest.fixture()
def saved(tmp_path, monkeypatch):
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    history.save([
        # week of Mon 3 Jul 2017
        _entry("A", "2017-07-03", 0.90, 200, reason="Lead time (days before arrival): 200", actual=1),
        _entry("B", "2017-07-05", 0.80, 5, actual=1),
        _entry("C", "2017-07-09", 0.20, 3, actual=0),
        # week of Mon 10 Jul 2017
        _entry("D", "2017-07-10", 0.60, 40, deposit="Non Refund", reason="Deposit type: Non-refundable (≥ full stay)",
               actual=0),
        _entry("E", "2017-07-12", 0.10, 400, segment="Direct", actual=0),
    ], "batch", "Test upload", 0.5, "abc")
    return insights.prepare(history.with_stay(history.load()))


def test_weekly_figures(saved):
    w = insights.weekly(saved)
    assert [str(x.date()) for x in w["week"]] == ["2017-07-03", "2017-07-10"]
    assert list(w["bookings"]) == [3, 2] and list(w["flagged"]) == [2, 1]
    assert list(w["expected_arrivals"]) == [1, 1]
    assert list(w["revenue_flagged"]) == [400.0, 200.0]          # 2 flagged × €100 × 2 nights, then 1 flagged
    assert list(w["actual_cancelled"]) == [2, 0]


def test_summary_and_bands(saved):
    s = insights.summary(saved)
    assert s["bookings"] == 5 and s["flagged"] == 3 and s["expected_arrivals"] == 2
    assert s["revenue"] == 1000.0 and s["revenue_flagged"] == 600.0 and s["nights_flagged"] == 6
    b = insights.bands(saved).set_index("band")["bookings"]
    assert list(b) == [2, 0, 1, 2]                               # 0.10/0.20 low, 0.60 high, 0.80/0.90 very high


def test_breakdown_keeps_lead_time_order(saved):
    b = insights.breakdown(saved, "lead_band")
    assert list(b["group"]) == ["0–7 days", "31–90 days", "181–365 days", "Over 365 days"]
    assert dict(zip(b["group"], b["share_flagged"]))["0–7 days"] == 0.5
    dep = insights.breakdown(saved, "deposit_type").set_index("group")
    assert dep.loc["Non-refundable (≥ full stay)", "share_flagged"] == 1.0


def test_reasons_and_actions(saved):
    r = insights.reasons(saved).set_index("reason")
    assert r.loc["Deposit type: No deposit", "bookings"] == 1
    assert "deposit" in r.loc["Deposit type: No deposit", "action"].lower()
    assert "agent or group organiser" in r.loc["Deposit type: Non-refundable (≥ full stay)", "action"]
    assert "30 days" in r.loc["Lead time (days before arrival)", "action"]
    assert abs(r["share_of_flagged"].sum() - 1) < 1e-9


def test_outcome_check(saved):
    c = insights.outcome_check(saved)
    assert (c["tp"], c["fp"], c["fn"], c["tn"]) == (2, 1, 0, 2)
    assert c["accuracy"] == 0.8 and abs(c["f1"] - 0.8) < 1e-9


def test_contact_list_and_attention_window(saved):
    c = insights.contact_list(saved)
    assert list(c["reference"]) == ["A", "B", "D"]               # soonest arrival first
    assert c["action"].str.len().gt(0).all()
    w, label = insights.attention_window(saved, today="2030-01-01")
    assert "Latest 4 weeks" in label and len(w) == 5
    w, label = insights.attention_window(saved, today="2017-07-10")
    assert label == "Arrivals from today" and set(w["reference"]) == {"D", "E"}


def test_action_list_page(saved):
    at = AppTest.from_file(str(APP / "views/actions.py"), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    assert next(m for m in at.metric if m.label == "Guests to contact").value == "3"
    assert list(at.dataframe[0].value["Reference"]) == ["A", "B", "D"]
    at.selectbox(key="act_reason").select("Lead time (days before arrival)").run()
    assert list(at.dataframe[0].value["Reference"]) == ["A"]


def test_expected_performance_from_saved_predictions(saved):
    from hotelsight import analytics
    d = analytics.from_predictions(history.with_stay(history.load()))
    s = analytics.summary(d)
    assert s["bookings"] == 5 and s["cancelled"] == 3               # A, B, D flagged as likely to cancel
    assert s["room_revenue"] == 400.0                               # C and E expected to stay: €100 × 2 nights each
    assert s["revenue_lost"] == 600.0 and s["rooms_sold"] == 4
    assert analytics.findings(d, expected=True) is not None
    assert sorted(d["reference"]) == ["A", "B", "C", "D", "E"]       # kept for the drill-down lists


def test_performance_page_switches_to_expected_results(saved):
    at = AppTest.from_file(str(APP / "views/performance_hotel.py"), default_timeout=180)
    at.session_state["perf_mode"] = "Current predicted bookings"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert next(m for m in at.metric if m.label == "Expected room revenue").value == "€400.00"
    assert next(m for m in at.metric if m.label == "Likely to cancel").value == "60.0%"
    assert next(m for m in at.metric if m.label == "Predicted reservations").value == "5"
    actual = AppTest.from_file(str(APP / "views/performance_hotel.py"), default_timeout=180).run()
    assert next(m for m in actual.metric if m.label == "Bookings").value == "119,208"   # history is unchanged


def test_insights_page_with_a_selected_week(saved):
    at = AppTest.from_file(str(APP / "views/insights.py"), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    assert next(m for m in at.metric if m.label == "Arrivals").value == "5"
    week_box = next(s for s in at.selectbox if s.label == "Arrival week")
    week_box.select_index(2).run()                               # week of 10 Jul 2017
    assert not at.exception, [e.value for e in at.exception]
    arrivals = next(m for m in at.metric if m.label == "Arrivals")
    assert arrivals.value == "2" and "-1 vs previous week" in arrivals.delta
    assert next(m for m in at.metric if m.label == "Likely to cancel").value == "50.0%"


def test_overview_switches_to_current_predicted_bookings(saved):
    at = AppTest.from_file(str(APP / "views/home.py"), default_timeout=180)
    at.session_state["ov_mode"] = "Current predicted bookings"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert next(m for m in at.metric if m.label == "Expected room revenue").value == "€400.00"
    likely = [m for m in at.metric if m.label == "Likely to cancel"]
    assert likely[0].value == "60.0%" and "vs usual for these months" in likely[0].delta
    history_view = AppTest.from_file(str(APP / "views/home.py"), default_timeout=180).run()
    assert any(m.label == "Room revenue" for m in history_view.metric)     # the default stays the dataset


def test_delete_selected_predictions(saved):
    ids = history.load().sort_values("reference")["id"].head(2).tolist()     # A and B
    assert history.delete_ids(ids) == 2
    left = history.load()
    assert len(left) == 3 and set(left["reference"]) == {"C", "D", "E"}
    assert history.delete_ids([]) == 0


def test_contact_schedule_and_call_plan(saved):
    c = insights.schedule(insights.contact_list(saved), today="2017-07-04")
    assert list(c["priority"]) == ["Arrival passed", "Contact today", "Contact today"]   # A passed, B and D within 7 days
    assert insights.schedule(insights.contact_list(saved), today="2017-06-20")["priority"].tolist() == [
        "This week", "Later", "Later"]                                                 # A in 13 days, B 15, D 20
    assert c["contact_by"].iloc[1] == pd.Timestamp("2017-07-04")                       # inside 7 days: today
    plan = insights.call_plan({"deposit_type": "No Deposit", "lead_time": 200, "previous_cancellations": 1,
                               "hotel": "City Hotel", "adults": 2}, "Deposit type: No deposit", 3,
                              pd.Timestamp("2017-07-10"), "A", "Ms Tan")
    assert plan["steps"][0] == insights.suggested_action("Deposit type: No deposit")
    assert any("cancelled 1 booking before" in s for s in plan["steps"]) and len(plan["steps"]) <= 5
    assert plan["script"].startswith("Hello Ms Tan") and "Monday 10 July 2017 for 3 nights, 2 guests" in plan["script"]


def test_follow_up_is_recorded_and_leaves_the_to_do_list(saved):
    at = AppTest.from_file(str(APP / "views/actions.py"), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    key = "A|2017-07-03"                                           # first row is open in the guest file
    at.selectbox(key=f"fu_status_{key}").select("Confirmed, will arrive")
    at.text_area(key=f"fu_note_{key}").input("Guest confirmed by phone.")
    next(b for b in at.button if b.label == "Save").click().run()
    assert not at.exception, [e.value for e in at.exception]
    fu = history.follow_ups()
    assert fu.iloc[0][["reference", "arrival", "status", "note"]].tolist() == [
        "A", "2017-07-03", "Confirmed, will arrive", "Guest confirmed by phone."]
    assert next(m for m in at.metric if m.label == "Guests to contact").value == "2"
    assert next(m for m in at.metric if m.label == "Followed up").value == "1 of 3"
    assert list(at.dataframe[0].value["Reference"]) == ["B", "D"]


def test_uploaded_guest_contact_is_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    e = _entry("A", "2017-07-03", 0.9, 10)
    history.save([{**e, "contact": {"name": "Ms Tan", "phone": "+60 12-345 6789"}}], "batch", "Up", 0.5, "abc")
    d = insights.prepare(history.with_stay(history.load()))
    assert d[["guest_name", "guest_phone", "guest_email"]].iloc[0].tolist() == ["Ms Tan", "+60 12-345 6789", ""]
    at = AppTest.from_file(str(APP / "views/actions.py"), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    assert list(at.dataframe[0].value["Guest"]) == ["Ms Tan"]


def test_reason_groups_match_the_reasons_table(saved):
    f = saved[(saved["flagged"] == 1) & (saved["reason"] != "")]
    counts = insights.reason_key(f).value_counts()
    for _, row in insights.reasons(saved).iterrows():
        assert counts[row["reason"]] == row["bookings"]          # a clicked row opens exactly its reservations


def test_every_risk_chart_shows_its_numbers(saved):
    at = AppTest.from_file(str(APP / "views/insights.py"), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    assert sum(e.label == "See all the numbers on this page" for e in at.expander) == 1
    for name in ["By week", "By group", "By risk band", "By reason"]:
        at.segmented_control(key="num_ins_table").set_value(name).run()
        assert not at.exception, (name, [e.value for e in at.exception])
    assert any("Click a bar to open its details" in c.value for c in at.caption)


def test_performance_page_shows_its_numbers_in_both_modes(saved):
    at = AppTest.from_file(str(APP / "views/performance_hotel.py"), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    assert sum(e.label == "See all the numbers in this tab" for e in at.expander) == 3
    for mode in ["Booking history dataset", "Current predicted bookings"]:
        at.segmented_control(key="perf_mode").set_value(mode).run()
        for panel, names in {"num_rev": ["By month", "Length of stay", "Booking pickup", "Busiest nights"],
                             "num_can": ["By month", "By lead time", "By deposit"],
                             "num_mix": ["By booking source", "By country", "By guest type", "By customer type"]}.items():
            for name in names:
                at.segmented_control(key=f"{panel}_table").set_value(name).run()
                assert not at.exception, (mode, name, [e.value for e in at.exception])


def _summary_inputs():
    h = history.with_stay(history.load())
    data = insights.prepare(h)
    data["id"] = h["id"]
    return data, h


def test_booking_summary_of_the_reservations_on_the_books(saved):
    from hotelsight import summary
    data, h = _summary_inputs()
    s = summary.booking_summary(data, h, today="2017-07-04")      # A has arrived, B C D E are still to come
    assert s["upcoming"] and s["reservations"] == 4 and s["flagged"] == 2          # B and D
    assert s["revenue"] == 800.0 and s["revenue_flagged"] == 400.0 and s["expected_revenue"] == 400.0
    assert s["nights"] == 8 and s["nights_expected"] == 4 and s["expected_adr"] == 100.0
    hz = s["horizons"].set_index("When")
    assert hz.loc["Next 7 days", "Arrivals"] == 3 and hz.loc["Next 7 days", "Likely to cancel"] == 2
    assert hz.loc["8–30 days", "Arrivals"] == 1                                      # E arrives in 8 days
    assert s["to_contact"] == 2 and s["contact_today"] == 2 and s["followed_up"] == 0
    history.set_follow_up("B", "2017-07-05", "Confirmed, will arrive")
    s = summary.booking_summary(data, h, follow_ups=history.follow_ups(), today="2017-07-04")
    assert s["followed_up"] == 1 and s["to_contact"] == 1 and list(s["contact"]["reference"]) == ["D"]


def test_booking_summary_compares_with_history_and_falls_back(saved):
    from hotelsight import batch, summary
    data, h = _summary_inputs()
    hist = pd.DataFrame({"arrival": pd.to_datetime(["2016-07-01", "2016-07-02", "2016-08-01", "2016-07-03"]),
                         "cancelled": [1, 0, 1, 0]})
    s = summary.booking_summary(data, h, history=hist, today="2030-01-01")             # nothing upcoming
    assert not s["upcoming"] and s["reservations"] == 5 and s["horizons"].empty
    assert s["history_rate"] == 1 / 3                                                  # July in the history
    assert summary.pdf_report(s)[:4] == b"%PDF" and summary.excel_report(s, batch.to_excel)[:2] == b"PK"
    assert any(k == "Compared with history" for _, k, _ in summary.summary_lines(s))


def test_overview_shows_the_booking_summary_for_current_predictions(saved):
    at = AppTest.from_file(str(APP / "views/home.py"), default_timeout=180).run()
    at.segmented_control(key="ov_mode").set_value("Current predicted bookings").run()
    assert not at.exception, [e.value for e in at.exception]
    m = {x.label: x for x in at.metric}
    assert m["Booked room revenue"].value == "€1,000" and m["Revenue at risk"].value == "€600.00"
    assert m["Expected room revenue"].value == "€400.00" and m["Reservations"].value == "5"
    assert m["Guests to contact"].value == "3"


def test_risk_chart_year_filter(saved):
    at = AppTest.from_file(str(APP / "views/insights.py"), default_timeout=180).run()
    assert at.selectbox(key="ins_chart_year").options == ["All years", "2017"]
    at.selectbox(key="ins_chart_year").select("2017").run()
    assert not at.exception, [e.value for e in at.exception]


def test_work_queues_retry_and_contact_log(saved):
    today = "2017-07-04"
    c = insights.schedule(insights.contact_list(saved), today=today).assign(status="To contact", retry_on=pd.NaT)
    q = insights.queue(c, today=today)
    assert q.set_index("reference")["queue"].to_dict() == {"A": "Past arrivals", "B": "Overdue", "D": "Overdue"}
    # B (arrives 5 Jul) was due on 28 Jun and D (10 Jul) on 3 Jul; on 3 Jul itself D is due today
    assert insights.queue(c, today="2017-07-03").set_index("reference").loc["D", "queue"] == "Today"
    c.loc[c["reference"] == "B", ["status", "retry_on"]] = ["No answer, try again", pd.Timestamp("2017-07-06")]
    c.loc[c["reference"] == "D", "status"] = "Confirmed, will arrive"
    q = insights.queue(c, today=today).set_index("reference")
    assert q.loc["B", "queue"] == "This week" and q.loc["B", "due"] == pd.Timestamp("2017-07-06")
    assert q.loc["D", "queue"] == "Done"
    history.set_follow_up("B", "2017-07-05", "No answer, try again", retry_on="2017-07-06", handled_by="Aina")
    history.set_follow_up("B", "2017-07-05", "Guest will cancel", "rang back", details={"Room": "released"})
    fu = history.follow_ups().set_index("reference")
    assert fu.loc["B", "status"] == "Guest will cancel" and fu.loc["B", "attempts"] == 2
    assert fu.loc["B", "details"] == {"Room": "released"} and pd.isna(fu.loc["B", "retry_on"])
    log = history.contact_log("B", "2017-07-05")
    assert log["status"].tolist() == ["Guest will cancel", "No answer, try again"]
    assert log["handled_by"].iloc[1] == "Aina" and log["retry_on"].iloc[1] == pd.Timestamp("2017-07-06")


def test_follow_up_results_and_messages(saved):
    c = insights.contact_list(saved).assign(status=["Confirmed, will arrive", "Guest will cancel", "To contact"])
    r = insights.results(c)
    assert (r["flagged"], r["contacted"], r["reached"], r["confirmed"], r["cancel"]) == (3, 2, 2, 1, 1)
    assert r["confirmed_value"] == c["stay_value"].iloc[0] and r["cancel_value"] == c["stay_value"].iloc[1]
    assert insights.short_reason("Lead time (days before arrival): 178") == "Lead time: 178"
    m = insights.messages({"hotel": "City Hotel"}, "A", "Ms Tan", pd.Timestamp("2017-07-10"), 3)
    assert m["email"].startswith("Subject: Your stay at the City Hotel, booking A") and "Dear Ms Tan" in m["email"]
    assert "Monday 10 July 2017" in m["text"] and "3 nights" in m["text"]


def test_save_and_next_opens_the_next_guest(saved):
    at = AppTest.from_file(str(APP / "views/actions.py"), default_timeout=180).run()
    at.selectbox(key="fu_status_A|2017-07-03").select("No answer, try again").run()
    assert any(d.label == "Try again on" for d in at.date_input)
    at.text_input(key="fu_who_A|2017-07-03").input("Aina")
    next(b for b in at.button if b.label == "Save and next guest").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert history.follow_ups().iloc[0][["reference", "status", "handled_by"]].tolist() == [
        "A", "No answer, try again", "Aina"]
    assert any(s.key == "fu_status_B|2017-07-05" for s in at.selectbox)           # B's file is open now
    assert next(t for t in at.text_input if t.key == "fu_who_B|2017-07-05").value == "Aina"


def test_every_page_counts_a_twice_saved_booking_once_and_agrees(saved):
    history.save([_entry("A", "2017-07-03", 0.90, 200, reason="Lead time (days before arrival): 200")],
                 "single", "Saved again", 0.5, "abc")                         # A is now saved twice
    history.set_follow_up("B", "2017-07-05", "Confirmed, will arrive")
    def card(page, label, state=None):
        at = AppTest.from_file(str(APP / page), default_timeout=180)
        for k, v in (state or {}).items():
            at.session_state[k] = v
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        return next(m for m in at.metric if m.label == label)
    assert card("views/insights.py", "Arrivals").value == "5"                  # not 6
    assert card("views/insights.py", "Revenue flagged").value == "€600.00"
    assert card("views/performance_hotel.py", "Predicted reservations",
                {"perf_mode": "Current predicted bookings"}).value == "5"
    assert card("views/performance_hotel.py", "Revenue at risk",
                {"perf_mode": "Current predicted bookings"}).value == "€600.00"
    overview = card("views/home.py", "Guests to contact", {"ov_mode": "Current predicted bookings"})
    actions = card("views/actions.py", "Followed up")
    assert overview.value == card("views/actions.py", "Guests to contact").value == "2"
    assert "1 of 3 followed up" in overview.delta and actions.value == "1 of 3"
