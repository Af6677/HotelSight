"""The Excel workbooks behind every 'Download all tables (Excel)' and 'Excel report' button."""
import io

import pandas as pd
from openpyxl import load_workbook

from hotelsight import excel_tables


def _month_table():
    return pd.DataFrame({"Month": ["January 2027", "February 2027", "Total"], "Arrivals": [10, 20, 30],
                         "Likely to cancel": [1, 5, 6], "Likely to cancel %": [10.0, 25.0, 20.0],
                         "Booked revenue (MYR)": [1000.0, 2500.5, 3500.5],
                         "Expected revenue (MYR)": [900.0, 2000.0, 2900.0], "Expected ADR (MYR)": [100.0, 80.0, 87.9],
                         "Revenue vs last year %": [5.0, -2.5, 1.0], "_Expected room nights": [9.0, 25.0, 34.0]})


def test_workbook_has_a_cover_and_one_formatted_sheet_per_table():
    tables = {"By month": _month_table(), "By reason": pd.DataFrame({"Main reason": ["Lead time: 200"],
                                                                      "Reservations": [3]}),
              "Empty": pd.DataFrame()}
    wb = load_workbook(io.BytesIO(excel_tables.workbook("Expected performance", tables, subtitle="Arrival year 2027")))
    assert wb.sheetnames == ["Contents", "By month", "By reason"]           # empty tables are left out
    toc = wb["Contents"]
    assert toc["B2"].value == "HotelSight" and toc["B3"].value == "Expected performance report"
    assert any(c.value == "Arrival year 2027" for c in toc["C"])
    ws = wb["By month"]
    assert ws["B2"].value == "By month" and ws["B6"].value == "Month" and ws.freeze_panes == "C7"
    assert ws.auto_filter.ref == "B6:I8"                                      # header and data, not the Total
    assert ws["E7"].number_format == '0.0"%"' and ws["F7"].number_format.startswith('"RM "#,##0;')
    assert ws["H7"].number_format.startswith('"RM "#,##0.00') and ws["I7"].number_format.startswith("+0.0")
    assert ws["F8"].value == 2500.5                                           # numbers stay numbers
    assert ws.column_dimensions["J"].hidden and ws["J6"].value == "Expected room nights"   # helper column
    assert any(c.hyperlink for c in ws[4])                                    # a way back to the contents


def test_total_row_is_live_and_follows_filters():
    """The Python Total row is replaced by SUBTOTAL formulas: sums of the visible rows, rates recalculated from
    the visible counts and amounts, and no total for a change against last year."""
    ws = load_workbook(io.BytesIO(excel_tables.workbook("T", {"By month": _month_table()})))["By month"]
    assert ws["B9"].value == "Total" and ws["B9"].font.bold
    assert ws["C9"].value == "=SUBTOTAL(109,C7:C8)"                                      # Arrivals
    assert ws["E9"].value == '=IFERROR(SUBTOTAL(109,D7:D8)/SUBTOTAL(109,C7:C8)*100,"")'  # Likely to cancel %
    assert ws["H9"].value == '=IFERROR(SUBTOTAL(109,G7:G8)/SUBTOTAL(109,J7:J8),"")'     # ADR = revenue / nights
    assert ws["I9"].value is None                                                         # change: not added up
    assert ws.max_row == 9                                                                # the old Total is gone


def test_group_tables_get_a_total_and_shares_add_up():
    t = pd.DataFrame({"Deposit": ["No deposit", "Non-refundable"], "Bookings": [80, 20],
                      "Share of bookings %": [80.0, 20.0], "Cancelled": [20, 19], "Cancelled %": [25.0, 95.0],
                      "Rooms sold": [300, 0], "Room revenue (EUR)": [30000.0, 0.0], "ADR (EUR)": [100.0, None]})
    ws = load_workbook(io.BytesIO(excel_tables.workbook("T", {"By deposit": t})))["By deposit"]
    assert ws["B9"].value == "Total"
    assert ws["D9"].value == "=SUBTOTAL(109,D7:D8)"                                       # share: summed
    assert ws["F9"].value == '=IFERROR(SUBTOTAL(109,E7:E8)/SUBTOTAL(109,C7:C8)*100,"")'   # Cancelled / Bookings
    assert ws["I9"].value == '=IFERROR(SUBTOTAL(109,H7:H8)/SUBTOTAL(109,G7:G8),"")'      # revenue / rooms sold


def test_summary_values_keep_their_own_format():
    t = pd.DataFrame({"Measure": ["Room revenue", "Cancellation rate"], "Value": pd.Series([1000.0, 37.1], dtype=object),
                      "Note": ["", ""]})
    t.attrs["value_formats"] = [excel_tables.money_format("EUR"), '0.0"%"']
    ws = load_workbook(io.BytesIO(excel_tables.workbook("T", {"Summary": t})))["Summary"]
    assert ws["C7"].value == 1000.0 and ws["C7"].number_format.startswith('"€"#,##0')
    assert ws["C8"].number_format == '0.0"%"' and ws["B9"].value is None              # no Total on a summary


def test_sheet_names_are_valid_and_unique():
    names = excel_tables._sheet_names(["By month", "By month", "Revenue / nights: a very long table name indeed"])
    assert names[0] == "By month" and names[1] != names[0]
    assert all(len(n) <= 31 and "/" not in n and ":" not in n for n in names)


def test_grouped_workbook_lists_sheets_under_their_tab():
    """The page Excel report: Overview first, then the sheets of each tab, and a table name used in two tabs
    ('By month') gets its tab in front so both sheets say what they are."""
    month = pd.DataFrame({"Month": ["July 2016", "Total"], "Bookings": [5, 5]})
    tables = {"Overview": {"Summary": pd.DataFrame({"Measure": ["Bookings"], "Value": ["5"], "Note": [""]}),
                           "Key findings": pd.DataFrame({"Finding": ["A"], "What the data shows": ["B"],
                                                         "Suggested action": ["C"]})},
              "Revenue": {"By month": month}, "Cancellations": {"By month": month, "By deposit": pd.DataFrame()}}
    wb = load_workbook(io.BytesIO(excel_tables.workbook("Actual performance", tables)))
    assert wb.sheetnames == ["Contents", "Summary", "Key findings", "Revenue by month", "Cancellations by month"]
    toc = wb["Contents"]
    sections = [c.value for c in toc["B"] if c.value]
    assert sections.index("Overview") < sections.index("Revenue") < sections.index("Cancellations")
    sheets = [c.value for c in toc["C"]]
    assert sheets.index("Summary") < sheets.index("Revenue by month") < sheets.index("Cancellations by month")
    assert "Cancellations" in wb["Cancellations by month"]["B3"].value        # each sheet names its tab
    assert excel_tables.DESCRIBE["Key findings"] in [c.value for c in toc["D"]]
