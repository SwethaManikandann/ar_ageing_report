"""Load the raw invoice CSV, fix what can be fixed safely and log every change."""
import re

import pandas as pd

REQUIRED = ["invoice_id", "customer_id", "customer_name", "customer_email", "invoice_date",
            "due_date", "payment_terms_days", "currency", "invoice_amount", "tax_amount",
            "total_amount", "amount_paid", "outstanding_amount", "payment_status", "country",
            "city", "sales_order_id", "last_reminder_date"]
AMOUNTS = ["invoice_amount", "tax_amount", "total_amount", "amount_paid", "outstanding_amount"]
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PLACEHOLDER_EMAILS = {"duplicate.copy@example.com"}
TOL = 0.01


def _good_email(value: str) -> bool:
    return bool(EMAIL.match(value)) and value not in PLACEHOLDER_EMAILS


def load_and_clean(path, config):
    df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError("The CSV is missing these columns: " + ", ".join(missing))
    raw_rows = len(df)
    df = df.apply(lambda col: col.str.strip())
    df["source_row"] = df.index + 2  # line number in the CSV
    issues = []

    def log(row, issue, action):
        issues.append({"source_row": int(row["source_row"]), "invoice_id": row["invoice_id"],
                       "customer_id": row["customer_id"], "issue": issue, "action": action})

    # 1. Duplicates: identical in everything except the e-mail address.
    keys = [c for c in REQUIRED if c != "customer_email"]
    df["_rank"] = (~df["customer_email"].map(_good_email)).astype(int)
    df = df.sort_values(["_rank", "source_row"])
    duplicate = df.duplicated(keys)
    for _, row in df[duplicate].iterrows():
        log(row, "Duplicate invoice", "Removed")
    df = df[~duplicate].sort_values("source_row").drop(columns="_rank").reset_index(drop=True)

    for _, row in df[df["invoice_id"].ne("") & df["invoice_id"].duplicated(keep=False)].iterrows():
        log(row, "Same invoice ID with different details", "Both kept - please review")

    # 2. Customer details: borrow from the same customer's other invoices.
    for column, valid, label in (("customer_name", bool, "name"),
                                 ("customer_email", _good_email, "email")):
        ok = df[column].map(valid).astype(bool)
        best = df[ok].groupby("customer_id")[column].agg(lambda s: s.mode().iat[0])
        for i in df.index[~ok]:
            fill = best.get(df.at[i, "customer_id"], "")
            action = "Filled from the customer's other invoices" if fill else "Left blank"
            log(df.loc[i], f"Missing or invalid customer {label}", action)
            df.at[i, column] = fill
    df.loc[df["customer_name"] == "", "customer_name"] = df["customer_id"]

    # 3. Types.
    for column in AMOUNTS + ["payment_terms_days"]:
        df[column] = pd.to_numeric(df[column].str.replace(",", ""), errors="coerce")
    for column in ("invoice_date", "due_date", "last_reminder_date"):
        raw = df[column]
        df[column] = pd.to_datetime(raw, format="%Y-%m-%d", errors="coerce")
        for i in df.index[raw.ne("") & df[column].isna()]:
            log(df.loc[i], f"Invalid {column}: {raw[i]}", "Treated as blank")

    keep = []
    df["review_flag"] = ""
    for i in df.index:
        row = df.loc[i].copy()

        if row["invoice_id"] == "":
            df.at[i, "invoice_id"] = f"NO-ID-ROW{row['source_row']}"
            log(row, "Missing invoice ID", "Temporary ID given")

        if row[AMOUNTS].isna().any():
            log(row, "Amount is blank or not a number", "Excluded from report")
            continue

        terms = row["payment_terms_days"]
        if pd.notna(terms) and terms < 0:
            log(row, f"Negative payment terms ({terms:.0f})", "Sign removed")
            terms = abs(terms)
            df.at[i, "payment_terms_days"] = terms

        # 4. Dates.
        invoice_date, due_date = row["invoice_date"], row["due_date"]
        days = pd.Timedelta(days=0 if pd.isna(terms) else int(terms))
        if pd.isna(due_date) and pd.notna(invoice_date) and pd.notna(terms):
            df.at[i, "due_date"] = invoice_date + days
            log(row, "Missing due date", "Invoice date + payment terms")
        elif pd.isna(invoice_date) and pd.notna(due_date) and pd.notna(terms):
            df.at[i, "invoice_date"] = due_date - days
            log(row, "Missing invoice date", "Due date - payment terms")
        elif pd.isna(due_date):
            log(row, "No usable due date", "Excluded from report")
            continue

        # 5. Amounts: invoice + tax is the source of truth for the total.
        net, tax = row["invoice_amount"], row["tax_amount"]
        if net < 0:
            log(row, "Negative invoice amount", "Sign removed (credit notes are not in this data)")
            net = abs(net)
            df.at[i, "invoice_amount"] = net
        total = round(net + tax, 2)
        if abs(total - row["total_amount"]) > TOL:
            log(row, f"Total {row['total_amount']:.2f} is not invoice + tax", f"Set to {total:.2f}")
        df.at[i, "total_amount"] = total

        paid, reported = row["amount_paid"], row["outstanding_amount"]
        if paid > total + TOL:
            balance = 0.0 if row["payment_status"] == "Paid" else min(max(reported, 0), total)
            df.at[i, "review_flag"] = "Paid more than billed"
            log(row, f"Amount paid {paid:.2f} exceeds total {total:.2f}",
                f"Balance kept at {balance:.2f} - please verify the receipt")
        else:
            balance = round(total - paid, 2)
            if abs(balance - reported) > TOL:
                log(row, f"Outstanding {reported:.2f} is not total - paid", f"Set to {balance:.2f}")
        df.at[i, "outstanding_amount"] = 0.0 if balance <= TOL else balance

        if row["payment_status"] not in ("Paid", "Open", "Overdue", "Partially Paid"):
            log(row, f"Unknown status '{row['payment_status']}'", "Status recalculated")
        keep.append(i)

    df = df.loc[keep].reset_index(drop=True)

    # 6. Currency.
    for i in df.index[df["currency"] == ""]:
        assumed = config["assumed_currency_if_blank"]
        df.at[i, "currency"] = assumed
        df.at[i, "review_flag"] = (df.at[i, "review_flag"] + "; Currency assumed").strip("; ")
        log(df.loc[i], "Missing currency", f"Assumed {assumed} - please verify")
    unknown = sorted(set(df["currency"]) - set(config["fx_rates_to_base"]))
    if unknown:
        raise ValueError(f"Add exchange rates in config.json for: {', '.join(unknown)}")

    columns = ["source_row", "invoice_id", "customer_id", "customer_name", "issue", "action"]
    names = df.drop_duplicates("customer_id").set_index("customer_id")["customer_name"]
    table = pd.DataFrame(issues, columns=[c for c in columns if c != "customer_name"])
    table["customer_name"] = table["customer_id"].map(names)
    return df, table[columns].sort_values("source_row"), raw_rows
