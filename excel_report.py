"""Formatted multi-sheet Excel report."""
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
import pandas as pd

from .ageing import STATUSES, bucket_labels

HEAD_FILL = PatternFill("solid", fgColor="1F3A5F")
HEAD_FONT = Font(bold=True, color="FFFFFF")
BOLD = Font(bold=True)
MONEY = "#,##0.00"
RISK_FILL = {"Critical": "F4B6B6", "High": "F9D2B0", "Medium": "FCE9A9", "Low": "DCE9F7", "Clear": "D5EFD5"}


def _put(ws, row, column, value, fmt=None):
    if isinstance(value, pd.Timestamp):
        value, fmt = value.date(), "dd-mmm-yyyy"
    elif value is None or (not isinstance(value, str) and pd.isna(value)):
        value = None
    cell = ws.cell(row=row, column=column, value=value)
    if isinstance(value, str):
        cell.data_type = "s"  # never let CSV text run as an Excel formula
    if fmt:
        cell.number_format = fmt
    elif isinstance(value, float):
        cell.number_format = MONEY
    return cell


def _header(ws, row, titles):
    for column, title in enumerate(titles, start=1):
        cell = _put(ws, row, column, title)
        cell.fill, cell.font = HEAD_FILL, HEAD_FONT
        cell.alignment = Alignment(vertical="center", wrap_text=True)


def _table(wb, name, frame, titles=None, totals=()):
    ws = wb.create_sheet(name)
    titles = titles or [c.replace("_", " ").title() for c in frame.columns]
    _header(ws, 1, titles)
    for r, values in enumerate(frame.itertuples(index=False), start=2):
        for c, value in enumerate(values, start=1):
            _put(ws, r, c, value)
    last = len(frame) + 1
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(titles))}{last}"
    if totals and len(frame):
        _put(ws, last + 2, 1, "TOTAL (filtered rows)").font = BOLD
        for column in totals:
            c = list(frame.columns).index(column) + 1
            letter = get_column_letter(c)
            ws.cell(last + 2, c).number_format = MONEY
            ws.cell(last + 2, c).value = f"=SUBTOTAL(9,{letter}2:{letter}{last})"
            ws.cell(last + 2, c).data_type = "f"
            ws.cell(last + 2, c).font = BOLD
    for c, title in enumerate(titles, start=1):
        sample = [len(str(v)) for v in frame.iloc[:300, c - 1]]
        ws.column_dimensions[get_column_letter(c)].width = min(max([len(title), 11, *sample]) + 2, 48)
    return ws


def write_excel(path, df, customers, issues, notes, as_of, config):
    base, labels = config["base_currency"], bucket_labels(config)
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    _put(ws, 1, 1, "Accounts Receivable Ageing Report").font = Font(bold=True, size=16)
    rates = ", ".join(f"1 {k} = {v} {base}" for k, v in config["fx_rates_to_base"].items() if k != base)
    _put(ws, 2, 1, f"As of {as_of:%d %b %Y}. Amounts in {base}. Rates (editable in config.json): {rates}")

    row = 4
    _header(ws, row, ["Headline", f"Amount ({base})"])
    overdue = df.loc[df["status"] == "Overdue", "outstanding_base"].sum()
    for label, value in (("Total billed", df["total_base"].sum()), ("Collected", df["collected_base"].sum()),
                         ("Outstanding", df["outstanding_base"].sum()), ("Of which overdue", overdue)):
        row += 1
        _put(ws, row, 1, label)
        _put(ws, row, 2, float(value))

    row += 2
    _header(ws, row, ["Payment status", f"Outstanding ({base})", "Invoices"])
    for status in STATUSES:
        row += 1
        part = df[df["status"] == status]
        _put(ws, row, 1, status)
        _put(ws, row, 2, float(part["outstanding_base"].sum()))
        _put(ws, row, 3, len(part))

    row += 2
    _header(ws, row, ["Ageing bucket", f"Outstanding ({base})", "Invoices"])
    first = row
    for label in labels:
        row += 1
        part = df[df["ageing_bucket"] == label]
        _put(ws, row, 1, label)
        _put(ws, row, 2, float(part["outstanding_base"].sum()))
        _put(ws, row, 3, len(part))
    chart = BarChart()
    chart.title, chart.legend = f"Outstanding by age ({base})", None
    chart.add_data(Reference(ws, min_col=2, min_row=first, max_row=row), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=first + 1, max_row=row))
    chart.width, chart.height = 20, 9
    chart.x_axis.delete = chart.y_axis.delete = False
    ws.add_chart(chart, "E4")

    row += 2
    _put(ws, row, 1, "Key observations").font = BOLD
    for note in notes:
        row += 1
        _put(ws, row, 1, "• " + note)
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 12

    money = ["billed", "collected", "outstanding", "overdue", "due_soon", "not_yet_due"]
    ageing = _table(wb, "Customer Ageing", customers, totals=money + labels)
    risk_column = list(customers.columns).index("risk") + 1
    for r, risk in enumerate(customers["risk"], start=2):
        ageing.cell(r, risk_column).fill = PatternFill("solid", fgColor=RISK_FILL[risk])

    columns = ["invoice_id", "customer_id", "customer_name", "customer_email", "invoice_date", "due_date",
               "days_overdue", "ageing_bucket", "status", "partially_paid", "currency", "total_amount",
               "amount_paid", "outstanding_amount", "outstanding_base", "country", "city",
               "sales_order_id", "last_reminder_date", "review_flag"]
    for name, status in (("Overdue", "Overdue"), ("Due Soon", "Due Soon"),
                         ("Not Yet Due", "Not Yet Due"), ("Paid", "Paid")):
        part = df[df["status"] == status]
        order = ["days_overdue", "outstanding_base"] if status == "Overdue" else ["due_date", "invoice_id"]
        part = part.sort_values(order, ascending=status != "Overdue")
        _table(wb, name, part[columns], totals=["outstanding_base"])
    _table(wb, "All Invoices", df[columns], totals=["outstanding_base"])
    _table(wb, "Data Quality", issues)

    for sheet in wb.worksheets:
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
    wb.save(path)
