"""Results recorded in Guest follow-up change the booking views (Overview, Expected performance), not the model's
own predictions."""
import pandas as pd

from hotelsight import history, insights, summary


def _saved(tmp_path, monkeypatch):
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    rec = {"adr": 100.0, "lead_time": 30, "stays_in_weekend_nights": 0, "stays_in_week_nights": 2}
    entries = [{"reference": f"R{i}", "hotel": "City Hotel", "arrival": "2030-03-12", "probability": p,
                "record": dict(rec), "actual": None} for i, p in enumerate([0.9, 0.8, 0.7, 0.6, 0.2])]
    history.save(entries, "batch", "Upload", 0.5, "abc")
    history.set_follow_up("R0", "2030-03-12", "Confirmed, will arrive")
    history.set_follow_up("R1", "2030-03-12", "Changed the booking", details={"New dates": "02 Apr 2030 – 05 Apr 2030"})
    history.set_follow_up("R2", "2030-03-12", "Guest will cancel", details={"Room": "released"})
    history.set_follow_up("R3", "2030-03-12", "No answer, try again", retry_on="2030-03-01")
    return history.load()


def test_results_change_the_booking_but_keep_the_model_result(tmp_path, monkeypatch):
    h = history.apply_follow_ups(_saved(tmp_path, monkeypatch), history.follow_ups()).set_index("reference")
    assert h["model_predicted_cancel"].to_dict() == {"R0": 1, "R1": 1, "R2": 1, "R3": 1, "R4": 0}
    assert h["predicted_cancel"].to_dict() == {"R0": 0, "R1": 0, "R2": 1, "R3": 1, "R4": 0}
    assert h["released"].to_dict() == {"R0": False, "R1": False, "R2": True, "R3": False, "R4": False}
    moved = h.loc["R1"]
    assert moved["arrival"] == "2030-04-02" and moved["follow_up_arrival"] == "2030-03-12"
    rec = pd.read_json(pd.io.common.StringIO(moved["inputs_json"]), typ="series")
    assert rec["stays_in_weekend_nights"] + rec["stays_in_week_nights"] == 3 and rec["lead_time"] == 51


def test_overview_counts_follow_the_recorded_results(tmp_path, monkeypatch):
    raw = _saved(tmp_path, monkeypatch)
    h = history.with_stay(history.apply_follow_ups(raw, history.follow_ups()))
    data = insights.prepare(h)
    data["id"] = h["id"]
    s = summary.booking_summary(data, h, follow_ups=history.follow_ups(), today=pd.Timestamp("2030-03-01"))
    assert s["reservations"] == 4                      # the guest who will cancel is off the books
    assert s["flagged"] == 1                           # only the guest who did not answer is still at risk
    assert s["revenue"] == 100 * (2 + 3 + 2 + 2)       # the changed booking now has 3 nights
    assert s["flagged_total"] == 4 and s["followed_up"] == 3 and s["to_contact"] == 1
    assert s["applied"] == {"confirmed": 1, "changed": 1, "cancelled": 1}
    assert "1 cancelled and taken off the books" in summary.applied_note(s["applied"])


def test_without_results_nothing_changes(tmp_path, monkeypatch):
    monkeypatch.setenv("HOTELSIGHT_HISTORY_DB", str(tmp_path / "h.db"))
    history.save([{"reference": "A", "hotel": "City Hotel", "arrival": "2030-03-12", "probability": 0.9,
                   "record": {"adr": 80.0}, "actual": None}], "batch", "Upload", 0.5, "abc")
    h = history.apply_follow_ups(history.load(), history.follow_ups())
    assert h["predicted_cancel"].tolist() == [1] and not h["released"].any() and summary.applied_note(
        summary.applied_results(insights.prepare(history.with_stay(h)))) == ""
