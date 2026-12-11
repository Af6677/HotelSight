"""Run every dashboard page headlessly with Streamlit's AppTest (charts are built, not drawn)."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app"
PAGES = ["streamlit_app.py", "views/home.py", "views/predict.py", "views/batch.py", "views/insights.py",
         "views/actions.py", "views/performance_hotel.py", "views/history.py", "views/evaluation.py",
         "views/explanations.py", "views/method.py"]


@pytest.mark.parametrize("page", PAGES)
def test_page_runs_without_errors(page):
    at = AppTest.from_file(str(APP / page), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]


def test_predict_default_booking():
    at = AppTest.from_file(str(APP / "views/predict.py"), default_timeout=180).run()
    at.button[0].click().run()
    assert not at.exception
    assert at.metric[0].label == "Cancellation probability" and at.metric[0].value.endswith("%")


def test_predict_example_matches_saved_prediction():
    at = AppTest.from_file(str(APP / "views/predict.py"), default_timeout=180).run()
    at.selectbox(key="example_choice").select("High risk – non-refundable, long lead time").run()
    at.button[0].click().run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "Saved test prediction" in text and "✓" in text


def test_batch_sample_is_scored_and_saved_to_history():
    from hotelsight import history
    before = len(history.load())
    at = AppTest.from_file(str(APP / "views/batch.py"), default_timeout=300).run()
    at.button(key="use_sample").click().run()
    at.button(key="run_batch").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert at.metric[4].label == "Reservations scored" and at.metric[4].value == "200"
    assert len(history.load()) == before + 200
    hist = AppTest.from_file(str(APP / "views/history.py"), default_timeout=180).run()
    assert not hist.exception and not hist.error
    assert hist.metric[0].label == "With a known outcome"         # earlier tests may add saved outcomes too
    assert int(hist.metric[0].value.replace(",", "")) >= 200


def test_model_check_stays_out_of_the_current_bookings(tmp_path, monkeypatch):
    from hotelsight import history
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    at = AppTest.from_file(str(APP / "views/batch.py"), default_timeout=300).run()
    at.button(key="use_sample").click().run()
    at.button(key="run_batch").click().run()
    assert not at.exception, [e.value for e in at.exception]
    saved = history.load()
    assert len(saved) == 200 and (saved["source"] == history.MODEL_CHECK).all()
    assert not [b for b in at.button if b.key in ("go_outlook", "go_actions")]          # no risk or action links
    for page in ("views/insights.py", "views/actions.py"):
        p = AppTest.from_file(str(APP / page), default_timeout=180).run()
        assert not p.exception and any("No saved predictions yet" in i.value for i in p.info)
    hist = AppTest.from_file(str(APP / "views/history.py"), default_timeout=180).run()
    assert not hist.exception and int(hist.metric[0].value.replace(",", "")) == 200      # still in the history


def test_risk_pages_open_on_upcoming_arrivals(tmp_path, monkeypatch):
    from hotelsight import history
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    history.save([_saved("PAST", "2017-03-01"), _saved("SOON", "2099-01-01")], "batch", "Upload", 0.5, "abc")
    at = AppTest.from_file(str(APP / "views/insights.py"), default_timeout=180).run()
    assert not at.exception
    assert at.selectbox(key=next(k for k in at.session_state if str(k).startswith("ins_year_"))).value == \
        "Upcoming arrivals"
    assert next(m for m in at.metric if m.label == "Arrivals").value == "1"


def test_hotel_performance_is_the_booking_history_only(tmp_path, monkeypatch):
    """Actual performance is the historical analysis: saved predictions never change it, and it has no data switch.
    The current predictions are analysed on Expected performance."""
    from hotelsight import history
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    history.save([_saved("SOON", "2099-01-01"), _saved("SAFE", "2099-01-01", 0.1)], "batch", "Upload", 0.5, "abc")
    at = AppTest.from_file(str(APP / "views/performance_hotel.py"), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    assert not [s for s in at.segmented_control if s.key == "perf_mode"]
    assert next(m for m in at.metric if m.label == "Bookings").value == "119,208"
    assert [t.label for t in at.tabs] == ["Key findings", "Revenue", "Cancellations", "Channels and guests"]
    stamp = " ".join(h.proto.body for h in at.get("html") if "hs-stamp" in h.proto.body)
    assert "Historical analysis" in stamp and "Jul 2015" in stamp and "saved prediction" not in stamp
    assert any("Model evaluation" in c.value for c in at.caption)
    ev = AppTest.from_file(str(APP / "views/evaluation.py"), default_timeout=180).run()
    assert not ev.exception, [e.value for e in ev.exception]
    assert [t.label for t in ev.tabs][:2] == ["Test results", "Value in money"]
    assert any(m.label == "Warned in advance" for m in ev.metric)          # the model's value moved here


def test_overview_data_stamp_names_only_the_source_of_the_chosen_view(tmp_path, monkeypatch):
    from hotelsight import history
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    history.save([_saved("SOON", "2099-01-01")], "batch", "Upload", 0.5, "abc")
    for mode, shown, hidden in [("Historical analysis", "arrivals Jul 2015", "saved prediction"),
                                ("Current prediction", "1 saved predictions, last saved", "Jul 2015")]:
        at = AppTest.from_file(str(APP / "views/home.py"), default_timeout=180)
        at.session_state["ov_mode"] = mode
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        stamp = " ".join(h.proto.body for h in at.get("html") if "hs-stamp" in h.proto.body)
        assert shown in stamp and hidden not in stamp, (mode, stamp)



def _saved(reference, arrival, probability=0.9):
    return {"reference": reference, "hotel": "City Hotel", "arrival": arrival, "probability": probability,
            "top_raising": "Deposit type: No deposit", "record": {"adr": 100.0, "stays_in_week_nights": 2}}


def test_overview_falls_back_to_the_latest_weeks_when_none_are_upcoming(tmp_path, monkeypatch):
    from hotelsight import history
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    history.save([_saved("PAST-1", "2017-03-01")], "single", "Single prediction", 0.5, "abc")
    at = AppTest.from_file(str(APP / "views/home.py"), default_timeout=180)
    at.session_state["ov_mode"] = "Current prediction"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert next(m for m in at.metric if m.label == "Guests to contact").value == "1"
    assert any("No upcoming arrivals" in str(getattr(x, "value", "")) or "No upcoming arrivals" in getattr(getattr(x, "proto", None), "body", "")
               for x in list(at.caption) + list(at.get("html")))
    assert list(next(t for t in at.dataframe if "Reference" in t.value).value["Reference"]) == ["PAST-1"]


def test_overview_puts_the_soonest_upcoming_arrival_first(tmp_path, monkeypatch):
    from hotelsight import history
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    history.save([_saved("LATER", "2099-06-01"), _saved("SOON", "2099-01-01"), _saved("PAST", "2017-03-01")],
                 "batch", "Upload", 0.5, "abc")
    at = AppTest.from_file(str(APP / "views/home.py"), default_timeout=180)
    at.session_state["ov_mode"] = "Current prediction"
    at.run()
    assert not at.exception
    assert next(m for m in at.metric if m.label == "Guests to contact").value == "2"      # the two upcoming ones
    assert list(next(t for t in at.dataframe if "Reference" in t.value).value["Reference"]) == ["SOON", "LATER"]
    past = AppTest.from_file(str(APP / "views/home.py"), default_timeout=180).run()     # the dataset view
    assert not past.exception
    assert {m.label for m in past.metric} == {"Room revenue", "Cancellation rate", "Revenue lost", "Bookings"}                              # nothing from the predictions


def test_overview_shows_the_latest_month_of_hotel_performance():
    at = AppTest.from_file(str(APP / "views/home.py"), default_timeout=180).run()
    assert not at.exception
    assert next(m for m in at.metric if m.label == "Room revenue").delta.endswith("vs last year")


def test_overview_says_so_when_no_predictions_are_saved(tmp_path, monkeypatch):
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))              # empty history
    at = AppTest.from_file(str(APP / "views/home.py"), default_timeout=180)
    at.session_state["ov_mode"] = "Current prediction"
    at.run()
    assert not at.exception
    assert not at.metric                                         # no history numbers shown as if they were current
    assert any("No predicted bookings yet" in h.proto.body for h in at.get("html"))


def test_predict_what_if_changes_the_score():
    at = AppTest.from_file(str(APP / "views/predict.py"), default_timeout=180).run()
    at.selectbox(key="example_choice").select("High risk – non-refundable, long lead time").run()
    at.button[0].click().run()
    before = at.metric[0].value
    at.selectbox(key="wi_field").select("deposit_type").run()
    at.selectbox(key="wi_val_deposit_type").select("No Deposit").run()
    assert not at.exception, [e.value for e in at.exception]
    after = next(m for m in at.metric if m.label == "Score after the change")
    assert after.value != before and "pts vs now" in after.delta


def test_predict_rejects_invalid_booking():
    at = AppTest.from_file(str(APP / "views/predict.py"), default_timeout=180).run()
    at.number_input(key="k_adults").set_value(0)          # form widgets submit together with the button
    at.button[0].click().run()
    assert any("at least one guest" in e.value for e in at.error)
    assert not at.metric                                   # no prediction shown


def test_demo_upcoming_arrivals_fill_the_overview(tmp_path, monkeypatch):
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    at = AppTest.from_file(str(APP / "views/batch.py"), default_timeout=300).run()
    at.button(key="use_demo").click().run()
    at.button(key="run_batch").click().run()
    assert not at.exception, [e.value for e in at.exception]
    home = AppTest.from_file(str(APP / "views/home.py"), default_timeout=180)
    home.session_state["ov_mode"] = "Current prediction"
    home.run()
    assert not home.exception
    assert any("Reservations arriving from today" in getattr(getattr(h, "proto", None), "body", "") for h in home.get("html"))
    assert "200 reservations" in next(m for m in home.metric if m.label == "Booked room revenue").delta
    assert len(home.metric) == 4                                     # the same four-number glance as the history view
    assert any("200 saved predictions" in h.value for h in home.get("html") if hasattr(h, "value"))


def test_dark_mode_switch_runs_every_page_in_the_dark_palette():
    import sys
    at = AppTest.from_file(str(APP / "streamlit_app.py"), default_timeout=180)
    at.session_state["dark_mode"] = True
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    common = sys.modules["common"]
    try:
        assert common.PAL == common.DARK and common.INK == common.DARK["ink"]
        assert at.toggle(key="dark_mode").value is True
        at.toggle(key="dark_mode").set_value(False).run()
        assert not at.exception and common.PAL == common.LIGHT
    finally:
        common.set_palette(False)                                 # leave the light palette for the other tests


def test_actual_performance_compares_years_and_lists_every_channel():
    """Revenue tab: the latest year against the same months a year earlier. Channels tab: a table of every channel,
    with a dash, not 'None', for a channel where nobody stayed."""
    at = AppTest.from_file(str(APP / "views/performance_hotel.py"), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    html = " ".join(h.proto.body for h in at.get("html"))
    assert "Jan–Aug 2017</b> earned" in html and "+23.2%" in html and "same months of 2016" in html
    table = next(t.value for t in at.dataframe if "Channel" in t.value.columns)
    ota = table[table["Channel"] == "Online travel agent"].iloc[0]
    assert ota["Bookings"] == 56408 and round(ota["Revenue lost (EUR)"]) == 10227646
    assert ota["ADR (EUR)"] == "115.46" and "–" in set(table["ADR (EUR)"])
    assert "Online travel agent</b> lost the most revenue" in html


def test_expected_performance_lists_channel_risk(tmp_path, monkeypatch):
    from hotelsight import history
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    history.save([_saved("SOON", "2099-01-01"), _saved("SAFE", "2099-01-01", 0.1)], "batch", "Upload", 0.5, "abc")
    at = AppTest.from_file(str(APP / "views/insights.py"), default_timeout=180).run()
    assert not at.exception, [e.value for e in at.exception]
    table = next(t.value for t in at.dataframe if "Channel" in t.value.columns and "Reservations" in t.value.columns)
    assert table["Reservations"].sum() == 2 and "Revenue at risk (EUR)" in table.columns


def test_deleting_one_upload_needs_its_own_tick_and_keeps_the_others(tmp_path, monkeypatch):
    from hotelsight import history
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    keep = history.save([_saved("KEEP-1", "2099-01-01"), _saved("KEEP-2", "2099-01-02")], "batch", "Keep", 0.5, "abc")
    gone = history.save([_saved("GONE-1", "2099-01-03")], "batch", "Gone", 0.5, "abc")
    at = AppTest.from_file(str(APP / "views/history.py"), default_timeout=180)
    at.session_state["hist_delete_batch"] = gone
    at.run()
    assert at.button(key="hist_delete_btn").disabled                   # nothing is deleted without the tick
    assert "deletes the 1 saved prediction of" in at.checkbox(key="hist_confirm_batch").label
    at.checkbox(key="hist_confirm_batch").check().run()
    at.button(key="hist_delete_btn").click().run()
    assert not at.exception, [e.value for e in at.exception]
    left = history.load()
    assert set(left["batch_id"]) == {keep} and len(left) == 2
    assert at.session_state["hist_confirm_batch"] is False             # the next upload needs a new tick
