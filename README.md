# AR Ageing Report Generator

## Run it
1. Install Python 3.9 or newer (python.org; on Windows tick "Add Python to PATH").
2. Unzip, then in VS Code: **File > Open Folder** > `AR_Ageing_Report_Generator`.
3. Install the "Python" extension if VS Code suggests it.
4. Press **F5** (or open `run.py` and click Run, or type `python run.py` in the terminal;
   on Mac/Linux use `python3 run.py`).

The first run needs internet to install pandas and openpyxl into a local `.venv`.
After that it works offline. The dashboard opens in your browser.

## Output (in `output/`)
| File | Contents |
|---|---|
| `AR_Ageing_Report_<date>.xlsx` | Summary, Customer Ageing, Overdue, Due Soon, Not Yet Due, Paid, All Invoices, Data Quality |
| `AR_Dashboard.html` | Interactive dashboard: KPIs, charts, filters, customer drill-down, reminder drafts, CSV download |
| `cleaned_invoices.csv` | The cleaned data used for the report |

## Options
    python run.py --as-of 2026-12-31        # age as at a specific date
    python run.py --input data/new.csv      # another file with the same columns
    python run.py --no-open

`config.json` holds exchange rates, the due-soon window and ageing buckets.
**The exchange rates are placeholder values, not live rates. Update them before real use.**

## Rules
- **Paid**: no balance. **Overdue**: balance and due date passed. **Due Soon**: due today
  or within 7 days. **Not Yet Due**: due later. Part-paid is shown as a separate flag.
- Status is recalculated from balance and dates; the CSV's `payment_status` is not trusted.
- Risk by oldest overdue invoice: >180 days Critical, >90 High, >30 Medium, otherwise Low.

## Data cleaning (every change is listed on the Data Quality sheet)
- Duplicates (same in every field except email) are removed.
- Total = invoice + tax; balance = total - paid. Negative amounts/terms lose the sign.
- Paid more than billed (unless marked Paid): reported balance kept and flagged for review.
- Invalid or missing dates are derived from the other date and payment terms.
- Blank currency is assumed INR and flagged.

## Tests
    python -m unittest discover -s tests      # after the first run; use the .venv Python if needed
