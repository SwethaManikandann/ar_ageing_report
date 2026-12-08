import argparse
import json
import sys
import webbrowser
from datetime import date
from pathlib import Path

import pandas as pd

from .ageing import add_ageing, customer_summary, insights
from .cleaning import load_and_clean
from .dashboard import write_dashboard
from .excel_report import write_excel


def main(root: Path) -> None:
    parser = argparse.ArgumentParser(description="AR Ageing Report Generator")
    parser.add_argument("--input", help="invoice CSV file (default: config.json)")
    parser.add_argument("--as-of", help="ageing date YYYY-MM-DD (default: today)")
    parser.add_argument("--no-open", action="store_true", help="do not open the dashboard")
    args = parser.parse_args()

    config = json.loads((root / "config.json").read_text(encoding="utf-8"))
    source = Path(args.input) if args.input else root / config["input_file"]
    if not source.exists():
        sys.exit(f"Input file not found: {source}")
    try:
        as_of = pd.Timestamp(args.as_of or config.get("as_of_date") or date.today()).normalize()
    except ValueError:
        sys.exit("The as-of date must look like YYYY-MM-DD.")
    out = root / config["output_dir"]
    out.mkdir(parents=True, exist_ok=True)

    try:
        invoices, issues, raw_rows = load_and_clean(source, config)
    except ValueError as error:
        sys.exit(str(error))
    invoices = add_ageing(invoices, as_of, config)
    customers = customer_summary(invoices, config)
    notes = insights(invoices, customers, config)

    stamp = as_of.strftime("%Y-%m-%d")
    excel_path = out / f"AR_Ageing_Report_{stamp}.xlsx"
    dashboard_path = out / "AR_Dashboard.html"
    try:
        write_excel(excel_path, invoices, customers, issues, notes, as_of, config)
        write_dashboard(dashboard_path, invoices, customers, notes, as_of, config)
        invoices.to_csv(out / "cleaned_invoices.csv", index=False, date_format="%Y-%m-%d")
    except PermissionError:
        sys.exit("Could not write the output. Close the report in Excel and run again.")

    base = config["base_currency"]
    open_total = invoices["outstanding_base"].sum()
    overdue = invoices.loc[invoices["status"] == "Overdue", "outstanding_base"].sum()
    print(f"\nAR Ageing as of {stamp}")
    print(f"  Rows read / invoices used : {raw_rows} / {len(invoices)}")
    print(f"  Outstanding ({base})       : {open_total:,.0f}")
    print(f"  Overdue ({base})           : {overdue:,.0f}")
    print(f"  Data issues logged        : {len(issues)}")
    print(f"\n  Excel report : {excel_path}")
    print(f"  Dashboard    : {dashboard_path}")

    if config.get("open_dashboard_after_run", True) and not args.no_open:
        webbrowser.open(dashboard_path.resolve().as_uri())
