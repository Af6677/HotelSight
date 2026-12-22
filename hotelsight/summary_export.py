"""The Overview's booking summary as a formatted Excel workbook, laid out like a hotel report pack.

The first sheet holds the figures a hotel manager acts on (revenue, risk, arrivals and the guests to call), and the
detail follows on later sheets. Every figure is an expected result from the saved predictions. HotelSight does not
store the number of rooms, so occupancy rate and RevPAR are not shown. Rooms expected to be occupied are shown instead.
The workbook is written with openpyxl and prints on A4. Amounts are held in euros and written in the currency the
dashboard shows (code and fx), with the rate used stated in the note at the end of the Summary sheet.
"""
from __future__ import annotations

import io

import numpy as np
import pandas as pd

from . import currency, insights
from .summary import attention_points, contact_order

NOTE = ("Expected results from the saved predictions, a planning guide and not a forecast. A reservation scored 50% "
        "or more counts as likely to cancel. Occupancy rate and RevPAR need the number of rooms, which HotelSight "
        "does not store.")


QUEUE_NAMES = {"Overdue": "Overdue", "Today": "Due today", "This week": "Due this week", "Later": "Later"}


# ====================================================================== Excel
EUR0, EUR2, PCT, INT, DATE, DAY = ('"€"#,##0', '"€"#,##0.00', "0.0%", "#,##0", "dd mmm yyyy", "ddd dd mmm yyyy")
C0 = 2                      # tables start in column B, so column A is a narrow margin


class _Book:
    """An openpyxl workbook laid out like a hotel report: a margin, a title on each sheet, roomy rows."""

    def __init__(self, generated: pd.Timestamp, code: str = currency.BASE, fx: dict | None = None):
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter
        self.wb = Workbook()
        self.wb.remove(self.wb.active)
        self.Font, self.Fill, self.Align, self.letter = Font, PatternFill, Alignment, get_column_letter
        self.line = Border(bottom=Side(style="thin", color="E0E5EC"))
        self.head_line = Border(bottom=Side(style="medium", color="1D4ED8"))
        self.total_line = Border(top=Side(style="medium", color="0F1B2D"), bottom=Side(style="medium", color="0F1B2D"))
        self.generated = generated
        self.widths, self.fixed, self.wrapped = {}, {}, {}
        self.code = code if code in currency.CURRENCIES else currency.BASE
        self.fx = fx or currency.load_rates()
        self.k = currency.rate(self.code, self.fx)
        _, self.sym, decimals = currency.CURRENCIES[self.code]
        self.formats = {EUR0: f'"{self.sym}"#,##0', EUR2: f'"{self.sym}"#,##0.00' if decimals else f'"{self.sym}"#,##0'}

    def fmt(self, f):
        """The number format to write: euro formats become the chosen currency's."""
        return self.formats.get(f, f)

    def head(self, col) -> str:
        return str(col).replace("(EUR)", f"({self.code})")

    def sheet(self, name: str, title: str, subtitle: str, landscape: bool = True):
        ws = self.wb.create_sheet(name)
        ws.sheet_view.showGridLines = False
        ws.sheet_view.zoomScale = 100
        ws.column_dimensions["A"].width = 3
        ws.row_dimensions[1].height = 12
        ws.cell(2, C0, title).font = self.Font(size=18, bold=True, color="0F1B2D")
        ws.row_dimensions[2].height = 30
        ws.cell(3, C0, subtitle).font = self.Font(size=10, color="55637A")
        ws.row_dimensions[3].height = 18
        ws.row_dimensions[4].height = 10
        ws.page_setup.orientation = "landscape" if landscape else "portrait"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_options.horizontalCentered = True
        ws.page_margins.left = ws.page_margins.right = 0.5
        ws.page_margins.top = ws.page_margins.bottom = 0.7
        ws.oddHeader.left.text = "HotelSight booking summary"
        ws.oddHeader.right.text = f"Generated {self.generated:%d %b %Y, %H:%M}"
        ws.oddFooter.left.text = title
        ws.oddFooter.right.text = "Page &P of &N"
        self.widths[ws.title], self.wrapped[ws.title] = {}, []
        return ws

    def _note_width(self, ws, col: int, text: str):
        w = self.widths[ws.title]
        w[col] = max(w.get(col, 0), len(text))

    def section(self, ws, row: int, text: str) -> int:
        ws.row_dimensions[row].height = 12                                 # a gap before each section
        ws.cell(row + 1, C0, text).font = self.Font(size=12, bold=True, color="1D4ED8")
        ws.row_dimensions[row + 1].height = 24
        return row + 2

    def note(self, ws, row: int, text: str, cols: int, chars: int, **font) -> int:
        """Long text merged across the table's columns and wrapped, so it stays inside the printed page."""
        ws.merge_cells(start_row=row, start_column=C0, end_row=row, end_column=C0 + cols - 1)
        c = ws.cell(row, C0, text)
        c.font = self.Font(**font)
        c.alignment = self.Align(wrap_text=True, vertical="center")
        ws.row_dimensions[row].height = 18 * (1 + len(text) // chars) + 4
        return row + 1

    def table(self, ws, row: int, df: pd.DataFrame, formats: dict | None = None, wrap: tuple = (),
              filter_: bool = False, freeze: bool = False, total: dict | None = None, highlight=None) -> int:
        """df from row, with a styled header and roomy rows. formats: column -> number format. total: column ->
        "sum", a formula maker (letters -> formula) or a text, for a bold totals row. highlight: column -> (value ->
        fill colour or None). Returns the next free row."""
        formats, highlight = formats or {}, highlight or {}
        cols = list(df.columns)
        df = df.copy()
        for col in cols:                                    # euro amounts converted to the chosen currency
            if formats.get(col) in (EUR0, EUR2):
                df[col] = pd.to_numeric(df[col], errors="coerce") * self.k
            elif df[col].dtype == object and self.code != currency.BASE:      # amounts inside texts, e.g. reasons
                df[col] = df[col].map(lambda v: currency.convert_text(v, self.code, self.fx))
        letter = {col: self.letter(C0 + j) for j, col in enumerate(cols)}
        numeric = {col: df[col].dtype != object for col in cols}
        ws.row_dimensions[row].height = 32
        for j, col in enumerate(cols):
            c = ws.cell(row, C0 + j, self.head(col))
            c.font = self.Font(bold=True, color="0F1B2D")
            c.fill = self.Fill("solid", fgColor="EAF0FB")
            c.border = self.head_line
            c.alignment = self.Align(vertical="center", wrap_text=True, indent=0 if numeric[col] and j else 1,
                                     horizontal="right" if numeric[col] and j else "left")
            name = self.head(col)                               # long headers wrap to two lines, never three
            self._note_width(ws, C0 + j, name if len(name) <= 14 else "x" * max(len(max(name.split(" "), key=len)),
                                                                                (len(name) + 3) // 2))
        for i, (_, r) in enumerate(df.iterrows(), 1):
            ws.row_dimensions[row + i].height = 20
            for j, col in enumerate(cols):
                v = r[col]
                if isinstance(v, np.integer):
                    v = int(v)
                elif isinstance(v, np.floating):
                    v = None if np.isnan(v) else float(v)
                elif isinstance(v, pd.Timestamp):
                    v = None if pd.isna(v) else v.to_pydatetime()
                elif v is None or (isinstance(v, float) and v != v):
                    v = None
                c = ws.cell(row + i, C0 + j, v)
                c.border = self.line
                if formats.get(col):
                    c.number_format = self.fmt(formats[col])
                c.alignment = self.Align(vertical="center", wrap_text=col in wrap,
                                         horizontal="left" if j == 0 or not numeric[col] else None,
                                         indent=1 if j == 0 or not numeric[col] else 0)
                if col in highlight and highlight[col](r[col]):
                    c.fill = self.Fill("solid", fgColor=highlight[col](r[col]))
                    c.font = self.Font(bold=True, color="B42D33")
                shown = self._shown(v, formats.get(col))
                if col in wrap:
                    self.wrapped[ws.title].append((row + i, C0 + j, shown))
                self._note_width(ws, C0 + j, shown if col not in wrap else shown[:66])
        last = row + len(df)
        if total and len(df):
            last += 1
            ws.row_dimensions[last].height = 22
            for j, col in enumerate(cols):
                spec = total.get(col)
                rng = f"{letter[col]}{row + 1}:{letter[col]}{row + len(df)}"
                # SUBTOTAL(109) adds only the rows still shown, so the Total follows Excel's own filter
                v = (f"=SUBTOTAL(109,{rng})" if spec == "sum" else spec(letter, row + 1, row + len(df)) if callable(spec)
                     else spec)
                c = ws.cell(last, C0 + j, v)
                c.font = self.Font(bold=True, color="0F1B2D")
                c.fill = self.Fill("solid", fgColor="F4F6FA")
                c.border = self.total_line
                if formats.get(col) and j:
                    c.number_format = self.fmt(formats[col])
                c.alignment = self.Align(vertical="center", indent=1 if j == 0 else 0,
                                         horizontal="left" if j == 0 else None)
        if filter_ and len(df):
            ws.auto_filter.ref = f"{letter[cols[0]]}{row}:{letter[cols[-1]]}{row + len(df)}"
        if freeze:
            ws.freeze_panes = ws.cell(row + 1, 1)
            ws.print_title_rows = f"{row}:{row}"
        return last + 1

    def _shown(self, v, fmt) -> str:
        if v is None:
            return ""
        if fmt in (EUR0, INT) and isinstance(v, (int, float)):
            return f"{self.sym}{v:,.0f}" if fmt == EUR0 else f"{v:,.0f}"
        if fmt == EUR2 and isinstance(v, (int, float)):
            return f"{self.sym}{v:,.2f}"
        if fmt in (PCT, "0%") and isinstance(v, (int, float)):
            return f"{v:.1%}" if fmt == PCT else f"{v:.0%}"
        if fmt in (DATE, DAY):
            return "Wed 09 Dec 2026" if fmt == DAY else "09 Dec 2026"
        return str(v)

    def finish(self) -> bytes:
        for ws in self.wb.worksheets:
            for col, w in self.widths[ws.title].items():
                ws.column_dimensions[self.letter(col)].width = min(max(w + 4, 11), 70)
            for col, w in self.fixed.get(ws.title, {}).items():
                ws.column_dimensions[self.letter(col)].width = w
            lines: dict = {}
            for r, col, text in self.wrapped[ws.title]:          # rows tall enough for their wrapped text
                per_line = ws.column_dimensions[self.letter(col)].width * 1.2
                lines[r] = max(lines.get(r, 1), int(np.ceil(len(text) / per_line)) if text else 1)
            for r, n in lines.items():
                ws.row_dimensions[r].height = max(20, 15 * n + 6)
        self.wb.active = 0
        buf = io.BytesIO()
        self.wb.save(buf)
        return buf.getvalue()


def excel_report(s: dict, generated=None, code: str = currency.BASE, fx: dict | None = None) -> bytes:
    """code: the currency to write amounts in (the dashboard's display currency). fx: the rate table it uses."""
    generated = pd.Timestamp(generated or pd.Timestamp.now())
    fx = fx or currency.load_rates()
    b = _Book(generated, code, fx)
    unit = "euro (EUR)" if b.code == currency.BASE else f"{currency.CURRENCIES[b.code][0]} ({b.code})"
    note = NOTE if b.code == currency.BASE else (
        f"{NOTE} Amounts converted from euro at 1 EUR = {b.k:,.4f} {b.code}, rates of "
        f"{pd.Timestamp(fx['date']):%d %b %Y}.")
    money = lambda x: "—" if x is None or x != x else currency.fmt(x, b.code, fx, 0)      # noqa: E731
    period = f"Arrivals {s['first']:%d %b %Y} – {s['last']:%d %b %Y}"
    ratio = lambda num, den: (lambda L, a, z: f'=IFERROR(SUBTOTAL(109,{L[num]}{a}:{L[num]}{z})/SUBTOTAL(109,{L[den]}{a}:{L[den]}{z}),"")')  # noqa: E731,E501

    # ---- Summary
    ws = b.sheet("Summary", "Booking summary", f"{s['label']}. {period}. Amounts in {unit}.", landscape=False)
    b.fixed[ws.title] = {C0: 34, C0 + 1: 16, C0 + 2: 17, C0 + 3: 17, C0 + 4: 17, C0 + 5: 18}
    row = b.section(ws, 5, "Key figures")
    kpis = pd.DataFrame([
        ("Booked room revenue", s["revenue"], EUR0, f"{s['nights']:,.0f} room nights booked"),
        ("Revenue at risk", s["revenue_flagged"], EUR0, f"{s['share_revenue_flagged']:.0%} of booked room revenue"),
        ("Expected room revenue", s["expected_revenue"], EUR0, "Booked revenue minus revenue at risk"),
        ("Expected ADR", s["expected_adr"], EUR2, "Expected room revenue per room night expected"),
        ("Reservations", s["reservations"], INT, f"{s['guests']:,} guests"),
        ("Likely to cancel", s["share_flagged"], PCT, f"{s['flagged']:,} of {s['reservations']:,} reservations"),
        ("Usual cancellation rate", s["history_rate"], PCT, "For the same arrival months in the booking history"),
        ("Expected arrivals", s["expected_arrivals"], INT, "Reservations not likely to cancel"),
        ("Room nights expected to stay", s["nights_expected"], INT, f"of {s['nights']:,.0f} booked"),
        ("Guests to contact", s["to_contact"], INT, f"{s['contact_today']:,} due now, {s['overdue']:,} overdue"),
        ("Followed up", s["followed_up"], INT, f"of {s['flagged_total']:,} reservations likely to cancel"),
    ], columns=["Measure", "Value", "_fmt", "Detail"])
    if s["history_rate"] is None:
        kpis = kpis[kpis["Measure"] != "Usual cancellation rate"]
    head = row
    row = b.table(ws, row, kpis[["Measure", "Value", "Detail"]])
    for i, fmt in enumerate(kpis["_fmt"], 1):                      # one number format per measure
        c = ws.cell(head + i, C0 + 1)
        if fmt in (EUR0, EUR2) and c.value is not None:
            c.value = c.value * b.k
        c.number_format = b.fmt(fmt)
        c.font = b.Font(bold=True, size=12, color="B42D33" if kpis.iloc[i - 1]["Measure"] in
                        ("Revenue at risk", "Likely to cancel") else "0F1B2D")
        ws.row_dimensions[head + i].height = 22
    for r_ in range(head, head + len(kpis) + 1):                 # the detail text spans the four right columns
        ws.merge_cells(start_row=r_, start_column=C0 + 2, end_row=r_, end_column=C0 + 5)
    points = attention_points(s, money)
    if points:
        row = b.section(ws, row, "Needs attention")
        for p in points:
            row = b.note(ws, row, f"•   {p}", 6, 105, size=11,
                         color="B42D33" if p.startswith("Reconfirm") else "0F1B2D")
    fmt_group = {"Arrivals": INT, "Likely to cancel": INT, "Share likely to cancel": PCT,
                 "Revenue at risk (EUR)": EUR0, "Expected revenue (EUR)": EUR0}
    tot_group = {"Arrivals": "sum", "Likely to cancel": "sum", "Revenue at risk (EUR)": "sum",
                 "Expected revenue (EUR)": "sum", "Share likely to cancel": ratio("Likely to cancel", "Arrivals")}
    for title, df in (("Arrivals by period", s["horizons"]), ("By property", s["properties"])):
        if len(df):
            row = b.section(ws, row, title)
            row = b.table(ws, row, df.assign(**{"Likely to cancel %": df["Likely to cancel %"] / 100})
                          .rename(columns={"Likely to cancel %": "Share likely to cancel"}), fmt_group,
                          total={df.columns[0]: "Total", **tot_group})
    ws.row_dimensions[row].height = 14
    b.note(ws, row + 1, note, 6, 115, italic=True, size=9, color="55637A")

    # ---- 14-Day Forecast
    nd = s.get("next_days")
    if nd is not None and len(nd):
        ws = b.sheet(f"{len(nd)}-Day Forecast", f"{len(nd)}-day forecast",
                     "Expected day by day from the saved reservations arriving from today. Guests already in the "
                     "hotel before today are not counted.")
        f = nd.rename(columns={"Rooms occupied (expected)": "Rooms occupied", "Expected check-ins": "Check-ins",
                               "Expected check-outs": "Check-outs"})
        b.table(ws, 6, f, {"Date": DAY, "Arrivals": INT, "Likely to cancel": INT, "Check-ins": INT,
                           "Check-outs": INT, "Rooms occupied": INT, "Room revenue (EUR)": EUR0, "ADR (EUR)": EUR2,
                           "Revenue at risk (EUR)": EUR0},
                freeze=True, highlight={"Likely to cancel": lambda v: "FDF1F1" if v else None},
                total={"Date": "Total", "Arrivals": "sum", "Likely to cancel": "sum", "Check-ins": "sum",
                       "Check-outs": "sum", "Rooms occupied": "sum", "Room revenue (EUR)": "sum",
                       "ADR (EUR)": ratio("Room revenue (EUR)", "Rooms occupied"), "Revenue at risk (EUR)": "sum"})

    # ---- Arrivals by Week
    w = s["weekly"]
    if len(w):
        ws = b.sheet("Arrivals by Week", "Arrivals by week", "Every reservation on the books by the week it "
                                                             "arrives. Each week starts on Monday.")
        b.table(ws, 6, pd.DataFrame({"Week starting": w["week"], "Arrivals": w["bookings"],
                                     "Likely to cancel": w["flagged"], "Share likely to cancel": w["share_flagged"],
                                     "Expected arrivals": w["expected_arrivals"], "Booked revenue (EUR)": w["revenue"],
                                     "Revenue at risk (EUR)": w["revenue_flagged"]}),
                {"Week starting": DATE, "Arrivals": INT, "Likely to cancel": INT, "Share likely to cancel": PCT,
                 "Expected arrivals": INT, "Booked revenue (EUR)": EUR0, "Revenue at risk (EUR)": EUR0},
                filter_=True, freeze=True,
                total={"Week starting": "Total", "Arrivals": "sum", "Likely to cancel": "sum",
                       "Share likely to cancel": ratio("Likely to cancel", "Arrivals"), "Expected arrivals": "sum",
                       "Booked revenue (EUR)": "sum", "Revenue at risk (EUR)": "sum"})

    # ---- Call List
    c = contact_order(s)
    ws = b.sheet("Call List", "Reconfirmation call list",
                 f"{len(c):,} guests likely to cancel who still need a call, most urgent first. The same list as the "
                 "Guest follow-up page.")
    get = lambda k: c[k] if k in c else pd.Series("", index=c.index)          # noqa: E731
    b.table(ws, 6, pd.DataFrame({
        "Queue": c["queue"].map(lambda q: QUEUE_NAMES.get(q, q)), "Call by": c["due"], "Arrival": c["arrival"],
        "Nights": c["nights"], "Reference": c["reference"], "Guest": get("guest_name"), "Phone": get("guest_phone"),
        "Email": get("guest_email"), "Property": c["hotel"], "Risk": c["probability"],
        "Stay value (EUR)": c["stay_value"], "Main reason": c["reason"].map(insights.short_reason),
        "Suggested action": c["action"]}) if len(c) else pd.DataFrame(
        columns=["Queue", "Call by", "Arrival", "Reference", "Guest", "Risk", "Suggested action"]),
        {"Call by": DATE, "Arrival": DATE, "Nights": INT, "Risk": "0%", "Stay value (EUR)": EUR2},
        wrap=("Suggested action", "Main reason"), filter_=True, freeze=True,
        highlight={"Queue": lambda q: "FDF1F1" if q in ("Overdue", "Due today") else None})

    # ---- Risk by Group, Reasons and Actions
    ws = b.sheet("Risk by Group", "Where the risk is",
                 "The group of each booking detail with the highest share likely to cancel. Patterns, not proven "
                 "causes.")
    risky = [{"Booking detail": n, "Riskiest group": g["group"], "Reservations": g["bookings"],
              "Likely to cancel": g["flagged"], "Share likely to cancel": g["share"],
              "Revenue at risk (EUR)": g["revenue_flagged"]} for n, g in s["riskiest"].items() if g]
    b.table(ws, 6, pd.DataFrame(risky) if risky else pd.DataFrame(columns=["Booking detail"]),
            {"Reservations": INT, "Likely to cancel": INT, "Share likely to cancel": PCT, "Revenue at risk (EUR)": EUR0},
            freeze=True)
    r = s["reasons"]
    if len(r):
        ws = b.sheet("Reasons and Actions", "Main reasons and what to do",
                     "The most common main reason among the reservations likely to cancel, with a suggested action.")
        b.table(ws, 6, pd.DataFrame({"Main reason": r["reason"], "Reservations": r["bookings"],
                                     "Share of flagged": r["share_of_flagged"],
                                     "Revenue at risk (EUR)": r["revenue_flagged"], "Suggested action": r["action"]}),
                {"Reservations": INT, "Share of flagged": PCT, "Revenue at risk (EUR)": EUR0},
                wrap=("Suggested action",), freeze=True)
    return b.finish()
