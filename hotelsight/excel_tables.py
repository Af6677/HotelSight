"""Any set of dashboard tables as one hotel-style Excel report: a Contents cover sheet, then one sheet per table.

Layout of every table sheet: a narrow margin column, a navy title band, a line on what the figures are and which
bookings they cover, a link back to the Contents sheet, then the table with a navy header row, light banding, number
formats read from the column names and a Total row. The Total row is made of live SUBTOTAL formulas, so when the
reader filters out some months, years or groups, the totals are worked out again from the rows still shown. Rates
(cancellation %, ADR) are recalculated from the visible counts and amounts, never summed. Every sheet prints on A4
with the report title, the date and page numbers.

Column name rules: '... (EUR)' or any other currency code in currency.CURRENCIES is money in that currency, with two
decimals for rates and ADR; '... %' is a percentage written as 0-100; '... vs ... %' or 'change %' is a signed
percentage; '... (pts)' is a signed difference in percentage points. A column whose name starts with '_' is a
helper for a Total formula (for example the room nights behind an ADR): it is written, hidden, at the right.

Date columns: a column of real dates, or of dates written as text the way the dashboard shows them ('05 Aug 2017',
'Sat 05 Aug 2017', 'August 2017', '2017-08'), is written as Excel dates with the same look, so Excel's own Date
Filters (this month, between two dates, a year or a month) work on it and the Total row follows them.

Optional DataFrame.attrs: 'describe' (the line under the title), 'total' (False for no Total row) and
'value_formats' (one Excel number format per row for a 'Value' column, as on a Summary sheet).
"""
from __future__ import annotations

import io
import math
import re

import pandas as pd

from . import currency

INK, MUTED, NAVY, BAND, TOTAL, LINE, LINK = "1F2937", "5B6676", "1F3A5F", "F4F6F9", "E6ECF5", "D5DBE5", "1D4ED8"
FONT = "Calibri"
TOP, LEFT = 6, 2                     # header row of every table, first table column (A is a margin)
BASES = ["Bookings", "Arrivals", "Reservations", "Bookings made", "Stays", "Cancellations"]
NO_TOTAL = {"Summary", "Key findings", "Busiest nights"}
_BAD = re.compile(r"[\[\]\:\*\?\/\\]")

# What each common table shows, for the Contents sheet and the line under each title.
DESCRIBE = {
    "Summary": "The headline figures of the page, as shown at its top",
    "Key findings": "The main patterns in plain words, each with a suggested action",
    "Revenue by year": "Room revenue, bookings and cancellations for each arrival year",
    "Revenue by month and year": "Room revenue for each month of arrival, one column per year",
    "By week": "Arrivals, likely cancellations and revenue for each week of arrival",
    "By month": "The same figures for each month of arrival",
    "Monthly results": "Bookings, cancellations, rooms sold, ADR and revenue for each month of arrival",
    "Revenue by month": "Room revenue for each month of arrival",
    "Cancellations by month": "Cancellation rate for each month of arrival",
    "Length of stay": "Stays and room revenue by number of nights",
    "By length of stay": "Reservations and risk by number of nights",
    "Booking pickup": "Bookings made in each month, and how many were later cancelled",
    "Busiest nights": "The 31 nights with the most rooms sold",
    "By lead time": "By days between booking and arrival",
    "By deposit": "By deposit type",
    "By risk band": "Reservations in each risk band, from Low to Very high",
    "Cancellation timing": "How long before arrival the guests cancelled",
    "By channel": "By booking source (market segment)",
    "By booking source": "By booking source (market segment)",
    "By country": "By guest country, the largest ones",
    "By guest type": "Returning against first-time guests",
    "By customer type": "Transient, contract, group and transient-party guests",
    "By reason": "The main reasons for a high risk, each with a suggested action",
}


def _sheet_names(names: list[str]) -> list[str]:
    """Excel sheet names: at most 31 characters, none of []:*?/\\ and all different."""
    out = []
    for n in names:
        base = _BAD.sub("-", str(n)).strip()[:31] or "Table"
        name, i = base, 2
        while name.lower() in (o.lower() for o in out) or name.lower() == "contents":
            name = f"{base[:28]} {i}"
            i += 1
        out.append(name)
    return out


def money_format(code: str, decimals: int = 0) -> str:
    """Excel format for an amount in a currency, negatives in red."""
    symbol = currency.CURRENCIES.get(code, ("", code + " ", 0))[1].replace('"', "")
    body = f'"{symbol}"#,##0' + (".00" if decimals else "")
    return f"{body};[Red]-{body}"


def number_format(name: str, values: pd.Series) -> str | None:
    """The Excel number format for one column, from its name and values (None for text)."""
    if not pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values):
        return None
    m = re.search(r"\(([A-Z]{3})\)\s*$", name)
    if m and m.group(1) in currency.CURRENCIES:
        return money_format(m.group(1), 2 if ("ADR" in name or "rate" in name.lower()) else 0)
    if name.endswith("(pts)"):
        return '+0.0" pts";[Red]-0.0" pts";0.0" pts"'
    if name.endswith("%") and (" vs " in name or "change" in name.lower()):
        return '+0.0"%";[Red]-0.0"%";0.0"%"'
    if name.endswith("%"):
        return '0.0"%"'
    v = values.dropna()
    if len(v) and (v % 1 != 0).any():
        return "0.0000" if v.abs().max() < 10 else "#,##0.00"
    return "#,##0"


def _flatten(tables: dict) -> tuple[dict, dict]:
    """Grouped tables {section: {name: df}} as one flat {name: df} plus {name: section}. A name used in more than
    one section gets its section in front ('By month' becomes 'Revenue by month'), so every sheet name says what
    it is. Plain {name: df} passes through with no sections."""
    if not any(isinstance(v, dict) for v in tables.values()):
        return tables, {}
    seen = {}
    for sec, group in tables.items():
        for name in group:
            seen[name] = seen.get(name, 0) + 1
    flat, section = {}, {}
    for sec, group in tables.items():
        for name, df in group.items():
            label = f"{sec} {name[0].lower()}{name[1:]}" if seen[name] > 1 else name
            flat[label], section[label] = df, sec
    return flat, section


def total_formula(name: str, letters: dict, first: int, last: int) -> str | None:
    """The live Total-row formula for one numeric column (None leaves the cell empty).

    Counts and amounts: SUBTOTAL(109, ...), the sum of the rows still shown after filtering. A rate is worked out
    again from the visible rows: 'Cancelled %' = Cancelled / Bookings, ADR = room revenue / rooms sold, so a
    filtered total is always right. Shares of a whole are summed (the share the visible rows cover). Changes
    against last year are left empty, because they cannot be added up."""
    def sub(col):
        return f"SUBTOTAL(109,{letters[col]}{first}:{letters[col]}{last})"

    def ratio(num, den, scale=""):
        return f'=IFERROR({sub(num)}/{sub(den)}{scale},"")'

    if name.endswith("(pts)") or " vs " in name or "change" in name.lower():
        return None
    if "ADR" in name:
        if "Expected" in name:
            num = next((c for c in letters if c.startswith("Expected revenue")), None)
            den = "Expected room nights" if "Expected room nights" in letters else None
        else:
            num = next((c for c in letters if c.startswith("Room revenue")), None)
            den = "Rooms sold" if "Rooms sold" in letters else None
        return ratio(num, den) if num and den else None
    if name.endswith("%"):
        if name.startswith("Share of"):
            return f"={sub(name)}"
        part = name[:-1].strip()
        base = next((b for b in BASES if b in letters and b != part), None)
        return ratio(part, base, "*100") if part in letters and base else None
    return f"={sub(name)}"


# Dates written as text by the dashboard, and the Excel format that shows them the same way.
DATE_TEXT = [("%d %b %Y", "dd mmm yyyy"), ("%a %d %b %Y", "ddd dd mmm yyyy"), ("%B %Y", "mmmm yyyy"),
             ("%b %Y", "mmm yyyy"), ("%Y-%m-%d", "dd mmm yyyy"), ("%Y-%m", "mmmm yyyy")]


def as_dates(values: pd.Series) -> tuple[pd.Series, str] | None:
    """The column as real dates and its Excel date format, or None when it is not a date column. Text counts only
    when every filled cell reads as a date in one of the DATE_TEXT forms (so 'January' alone, with no year, stays
    text: Excel cannot know its year)."""
    if pd.api.types.is_datetime64_any_dtype(values):
        v = pd.to_datetime(values)
        timed = (v.dropna() != v.dropna().dt.normalize()).any()
        return v, ("dd mmm yyyy hh:mm" if timed else "dd mmm yyyy")
    v = values.dropna()
    if not len(v) or not all(isinstance(x, (str, pd.Timestamp)) for x in v):
        return None
    if all(isinstance(x, pd.Timestamp) for x in v):
        return pd.to_datetime(values), "dd mmm yyyy"
    for pattern, excel in DATE_TEXT:
        out = pd.to_datetime(values, format=pattern, errors="coerce")
        if out.notna().sum() == len(v):
            return out, excel
    return None


def _width(name: str, values: pd.Series, fmt: str | None) -> tuple[float, bool]:
    """A column width that fits the figures without crowding, and whether long text in it should wrap."""
    head = max([len(w) for w in str(name).split()] + [len(str(name)) / 2.2])     # the header wraps onto two lines
    v = values.dropna()
    if fmt:
        longest = max([len(f"{x:,.2f}") for x in v.head(400)] + [4]) + (3 if '"' in fmt else 0)
        return min(max(head, longest) + 3, 18), False
    longest = max([len(str(x)) for x in v.head(400)] + [4])
    return min(max(head, longest) + 3, 42), longest > 42


def workbook(title: str, tables: dict, subtitle: str = "", note: str = "", generated=None) -> bytes:
    """tables maps a table name to a DataFrame (empty ones are left out), or a section name to such a dict, in
    which case the Contents sheet lists the sheets under each section. Returns the .xlsx bytes."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as col_letter

    generated = pd.Timestamp(generated) if generated is not None else pd.Timestamp.now()
    tables, section_of = _flatten(tables)
    tables = {k: v for k, v in tables.items() if v is not None and len(v)}
    names = _sheet_names(list(tables))
    stamp = f"{generated:%d %b %Y, %H:%M}"

    fill = lambda c: PatternFill("solid", start_color=c, end_color=c)            # noqa: E731
    font = lambda **k: Font(name=FONT, **{"size": 10, "color": INK, **k})        # noqa: E731
    hair, thin = Side(style="thin", color=LINE), Side(style="thin", color=NAVY)

    wb = Workbook()
    wb.properties.title, wb.properties.creator = f"HotelSight – {title}", "HotelSight"

    def print_setup(ws, wide, rows_to_repeat=None):
        ws.sheet_view.showGridLines = False
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.orientation = "landscape" if wide else "portrait"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_options.horizontalCentered = True
        ws.page_margins.left = ws.page_margins.right = 0.4
        ws.page_margins.top = ws.page_margins.bottom = 0.6
        ws.oddHeader.left.text, ws.oddHeader.left.size = f"HotelSight – {title}", 9
        ws.oddHeader.right.text, ws.oddHeader.right.size = ws.title, 9
        ws.oddFooter.left.text, ws.oddFooter.left.size = f"Prepared {stamp}", 9
        ws.oddFooter.right.text, ws.oddFooter.right.size = "Page &P of &N", 9
        if rows_to_repeat:
            ws.print_title_rows = rows_to_repeat

    def band(ws, row, last_col, text, size=14, height=26):
        """The navy title band across the width of the table."""
        for c in range(LEFT, last_col + 1):
            ws.cell(row=row, column=c).fill = fill(NAVY)
        cell = ws.cell(row=row, column=LEFT, value=text)
        cell.font, cell.alignment = font(bold=True, size=size, color="FFFFFF"), Alignment(vertical="center", indent=1)
        ws.row_dimensions[row].height = height

    # ------------------------------------------------------------------ Contents: the cover of the report
    toc = wb.active
    toc.title = "Contents"
    toc.column_dimensions["A"].width = 2
    for col, w in zip("BCDE", (24, 30, 62, 9)):
        toc.column_dimensions[col].width = w
    toc.row_dimensions[1].height = 8
    band(toc, 2, 5, "HotelSight", size=18, height=34)
    toc.cell(row=3, column=LEFT, value=f"{title} report").font = font(bold=True, size=14, color=NAVY)
    toc.row_dimensions[3].height = 24
    info = [("Prepared", stamp)] + ([("Selection", subtitle)] if subtitle else []) + ([("About", note)] if note else [])
    r = 5
    for label, value in info:
        toc.cell(row=r, column=LEFT, value=label).font = font(bold=True, color=MUTED)
        cell = toc.cell(row=r, column=LEFT + 1, value=value)
        cell.font, cell.alignment = font(), Alignment(wrap_text=True, vertical="top")
        toc.merge_cells(start_row=r, start_column=LEFT + 1, end_row=r, end_column=5)
        toc.row_dimensions[r].height = 15 * max(1, math.ceil(len(str(value)) / 105))
        r += 1
    r += 1
    for c, h in enumerate(["Section", "Sheet", "What it shows", "Rows"], LEFT):
        cell = toc.cell(row=r, column=c, value=h)
        cell.font, cell.fill = font(bold=True, color="FFFFFF"), fill(NAVY)
        cell.alignment = Alignment(vertical="center", horizontal="right" if h == "Rows" else "left",
                                   indent=0 if h == "Rows" else 1)
    toc.row_dimensions[r].height = 22
    current = None
    for sheet, (name, df) in zip(names, tables.items()):
        r += 1
        sec = section_of.get(name, "")
        new_group = sec != current
        current = sec
        rows = len(df) - int(str(df.iloc[-1, 0]) == "Total")
        values = [sec if new_group else "", sheet, df.attrs.get("describe") or DESCRIBE.get(name, ""), rows]
        for c, v in enumerate(values, LEFT):
            cell = toc.cell(row=r, column=c, value=v)
            cell.font, cell.alignment = font(), Alignment(vertical="center", indent=0 if c == 5 else 1)
            cell.border = Border(top=thin if new_group else None, bottom=hair)
        toc.cell(row=r, column=LEFT).font = font(bold=True, color=NAVY)
        toc.cell(row=r, column=LEFT + 1).hyperlink = f"#'{sheet}'!A1"
        toc.cell(row=r, column=LEFT + 1).font = font(color=LINK, underline="single")
        toc.cell(row=r, column=5).number_format = "#,##0"
        toc.row_dimensions[r].height = 19
    print_setup(toc, wide=False)

    # ------------------------------------------------------------------ one sheet per table
    for sheet, (name, df) in zip(names, tables.items()):
        ws = wb.create_sheet(sheet)
        attrs = dict(df.attrs)
        df = df.reset_index(drop=True)
        if len(df) and str(df.iloc[-1, 0]) == "Total":            # the Total row is rebuilt below as formulas
            df = df.iloc[:-1]
        helpers = [c for c in df.columns if str(c).startswith("_")]
        df = df[[c for c in df.columns if c not in helpers] + helpers]
        shown = [str(c).lstrip("_") for c in df.columns]
        ncol = len(shown)
        last_col = LEFT + ncol - 1 - len(helpers)
        letters = {s: col_letter(LEFT + j) for j, s in enumerate(shown)}
        formats = {s: number_format(s, df[c]) for s, c in zip(shown, df.columns)}
        date_formats = {}                          # real Excel dates, so Excel offers Date Filters on them
        for s, c in zip(shown, df.columns):
            if formats[s] is None and s != "Value":
                got = as_dates(df[c])
                if got is not None:
                    df = df.assign(**{c: got[0].astype(object).where(got[0].notna(), None)})
                    date_formats[s] = got[1]

        # title band, what the sheet shows, and a way back to the contents
        ws.column_dimensions["A"].width = 2
        ws.row_dimensions[1].height = 8
        band(ws, 2, max(last_col, LEFT + 2), name)
        where = " · ".join(x for x in [title, section_of.get(name, ""), subtitle] if x)
        ws.cell(row=3, column=LEFT, value=where).font = font(size=9, color=MUTED, italic=True)
        what = attrs.get("describe") or DESCRIBE.get(name, "")
        if what:
            ws.cell(row=4, column=LEFT, value=what).font = font(size=9, color=MUTED)
        back = ws.cell(row=4, column=max(last_col, LEFT + 2), value="Back to contents")
        back.hyperlink, back.font = "#'Contents'!A1", font(size=9, color=LINK, underline="single")
        back.alignment = Alignment(horizontal="right")

        # header row
        for j, s in enumerate(shown):
            cell = ws.cell(row=TOP, column=LEFT + j, value=s)
            cell.font, cell.fill = font(bold=True, color="FFFFFF"), fill(NAVY)
            cell.alignment = Alignment(wrap_text=True, vertical="center", indent=0 if formats[s] else 1,
                                       horizontal="right" if formats[s] else "left")
        ws.row_dimensions[TOP].height = 32

        # body
        value_formats = attrs.get("value_formats")
        widths = {s: _width(s, df[c], formats[s]) for s, c in zip(shown, df.columns)}
        for s, f in date_formats.items():
            # room for the longest date as shown ('September 2027', 'Wed 27 Sep 2017') plus the filter button
            longest = 15 if "mmmm" in f else 16 if "ddd" in f else 12
            widths[s] = (max(len(s) / 2.2, longest) + 6, False)
        if value_formats and "Value" in widths:
            widths["Value"] = (16, False)
        first, last = TOP + 1, TOP + len(df)
        for i, rec in enumerate(df.itertuples(index=False)):
            r = first + i
            lines = 1
            for j, (s, v) in enumerate(zip(shown, rec)):
                if v is not None and not isinstance(v, str) and pd.isna(v):
                    v = None
                elif isinstance(v, pd.Timestamp):
                    v = v.to_pydatetime()
                cell = ws.cell(row=r, column=LEFT + j, value=v)
                fmt = value_formats[i] if (value_formats and s == "Value" and i < len(value_formats)) else formats[s]
                numeric = bool(fmt) and v is not None and not isinstance(v, str)
                if numeric:
                    cell.number_format = fmt
                elif s in date_formats and v is not None:
                    cell.number_format = date_formats[s]
                wrap = isinstance(v, str) and len(v) > widths[s][0] - 2
                if wrap:                                  # Calibri 10 fits about 1.1 characters per width unit
                    lines = max(lines, math.ceil(len(v) / max(widths[s][0] * 1.1 - 2, 8)))
                cell.font = font()
                cell.border = Border(bottom=hair)
                cell.alignment = Alignment(vertical="center", wrap_text=wrap, indent=0 if numeric else 1,
                                           horizontal="right" if numeric else None)
                if i % 2 == 1:
                    cell.fill = fill(BAND)
            ws.row_dimensions[r].height = max(19, 14 * lines + 5)

        # the live Total row
        want_total = (attrs.get("total", True) and name not in NO_TOTAL and len(df) > 1 and ncol > 1
                      and not formats[shown[0]] and any(formats[s] for s in shown[1:]))
        end = last
        if want_total:
            end = last + 1
            ws.cell(row=end, column=LEFT, value="Total")
            for j, s in enumerate(shown):
                cell = ws.cell(row=end, column=LEFT + j)
                num = bool(j and formats[s])
                if num:
                    f = total_formula(s, letters, first, last)
                    if f:
                        cell.value, cell.number_format = f, formats[s]
                cell.font, cell.fill = font(bold=True), fill(TOTAL)
                cell.border = Border(top=thin, bottom=Side(style="double", color=NAVY))
                cell.alignment = Alignment(vertical="center", indent=0 if num else 1,
                                           horizontal="right" if num else None)
            ws.row_dimensions[end].height = 21

        for s in shown:
            ws.column_dimensions[letters[s]].width = widths[s][0]
        for s in shown[ncol - len(helpers):]:
            ws.column_dimensions[letters[s]].hidden = True
        ws.freeze_panes = ws.cell(row=first, column=LEFT + 1 if not formats[shown[0]] else LEFT)
        ws.auto_filter.ref = f"{col_letter(LEFT)}{TOP}:{col_letter(last_col)}{max(last, first)}"
        ws.print_area = f"A1:{col_letter(max(last_col, LEFT + 2))}{end}"
        print_setup(ws, wide=(last_col - LEFT + 1) > 5, rows_to_repeat=f"{TOP}:{TOP}")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def file_name(title: str, generated=None) -> str:
    """HotelSight_<title>_<date>.xlsx with only safe characters."""
    generated = pd.Timestamp(generated) if generated is not None else pd.Timestamp.now()
    slug = re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")
    return f"HotelSight_{slug}_{generated:%Y-%m-%d}.xlsx"
