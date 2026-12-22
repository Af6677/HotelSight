"""The one-workbook Excel report at the top of Expected performance and Actual performance: a Summary and Key
findings first, then every table of the page grouped by tab."""
import io
import sys
from pathlib import Path

from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

from hotelsight import excel_tables, history

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
import common  # noqa: E402

from test_insights import saved, _entry  # noqa: E402,F401  (the small known history of the insights tests)


def _run(monkeypatch, page):
    """Run a page and return the (title, tables, button key) of every Excel download it offered."""
    offered = []
    real = common.excel_download

    def spy(title, tables, key, **kw):
        offered.append((title, tables, key, kw))
        return real(title, tables, key, **kw)

    monkeypatch.setattr(common, "excel_download", spy)
    at = AppTest.from_file(str(APP / "views" / page), default_timeout=240).run()
    assert not at.exception, [e.value for e in at.exception]
    return offered


def _report(offered, key):
    title, tables, _, kw = next(o for o in offered if o[2] == key)
    assert kw.get("label") == "Excel report"
    return title, tables, load_workbook(io.BytesIO(excel_tables.workbook(title, tables, subtitle=kw.get("subtitle", ""))))


def test_expected_performance_report(saved, monkeypatch):
    title, tables, wb = _report(_run(monkeypatch, "insights.py"), "ins_report")
    assert list(tables) == ["Overview", "Revenue", "Cancellations", "Channels and guests"]
    assert wb.sheetnames[:7] == ["Contents", "Summary", "Key findings", "Revenue by year", "Revenue by month and year",
                                 "By week", "By month"]
    summary = {r[1]: r[2] for r in wb["Summary"].iter_rows(min_row=7, values_only=True)}
    assert summary["Arrivals"] == 5 and summary["Likely to cancel"] == 60.0              # numbers, not text
    years = wb["Revenue by year"]
    assert years["B7"].value == "2017" and years["C7"].value == 5
    assert years["B8"].value is None                    # one year only: a Total row would just repeat it
    assert wb["Key findings"]["B6"].value == "Finding" and wb["Key findings"].max_row >= 7
    assert "<" not in " ".join(str(c) for r in wb["Key findings"].iter_rows(values_only=True) for c in r if c)


def test_actual_performance_report(monkeypatch):
    title, tables, wb = _report(_run(monkeypatch, "performance_hotel.py"), "perf_report")
    assert list(tables) == ["Overview", "Revenue", "Cancellations", "Channels and guests"]
    names = wb.sheetnames
    assert names[:5] == ["Contents", "Summary", "Key findings", "Revenue by year", "Revenue by month and year"]
    assert "By month" in names and not any(n.startswith("By month ") for n in names)   # the copy is left out
    summary = {r[1]: r[2] for r in wb["Summary"].iter_rows(min_row=7, values_only=True)}
    assert summary["Bookings"] == 119208
    years = [r[1] for r in wb["Revenue by year"].iter_rows(min_row=7, values_only=True)]
    assert years == ["2015", "2016", "2017", "Total"]
    total = [c.value for c in wb["Revenue by year"][10]]
    assert "=SUBTOTAL(109,C7:C9)" in total                                     # Bookings follow the filters
    assert '=IFERROR(SUBTOTAL(109,H7:H9)/SUBTOTAL(109,F7:F9),"")' in total      # ADR = revenue / rooms sold
    assert any(c.value == "Both hotels · All years · All months" for c in wb["Contents"]["C"])


def test_date_columns_are_real_excel_dates(saved, monkeypatch):
    """Dates go to Excel as dates, not text, so Excel's Date Filters work and the Total row follows them."""
    import datetime
    _, _, wb = _report(_run(monkeypatch, "insights.py"), "ins_report")
    week = wb["By week"]
    assert isinstance(week["B7"].value, datetime.datetime) and week["B7"].number_format == "dd mmm yyyy"
    assert isinstance(wb["By month"]["B7"].value, datetime.datetime) and wb["By month"]["B7"].number_format == "mmmm yyyy"
    total = next(r for r in range(7, week.max_row + 1) if week.cell(row=r, column=2).value == "Total")
    assert str(week.cell(row=total, column=3).value).startswith("=SUBTOTAL(109,")
    assert wb["Revenue by month and year"]["B7"].value == "July"          # months across years stay text


def test_as_dates_reads_the_dashboard_forms():
    import pandas as pd
    for text, fmt in [("05 Aug 2017", "dd mmm yyyy"), ("Sat 05 Aug 2017", "ddd dd mmm yyyy"),
                      ("August 2017", "mmmm yyyy"), ("2017-08", "mmmm yyyy")]:
        v, f = excel_tables.as_dates(pd.Series([text, None]))
        assert v.iloc[0] == pd.Timestamp(2017, 8, 5 if "05" in text else 1) and f == fmt
    assert excel_tables.as_dates(pd.Series(["January", "February"])) is None
    assert excel_tables.as_dates(pd.Series(["Portugal", "05 Aug 2017"])) is None
