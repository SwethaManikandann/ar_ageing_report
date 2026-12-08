"""Ageing buckets, payment status and the customer-level summary."""
import pandas as pd

STATUSES = ["Overdue", "Due Soon", "Not Yet Due", "Paid"]


def bucket_labels(config):
    labels, low = ["Not overdue"], 1
    for limit in config["ageing_bucket_limits"]:
        labels.append(f"{low}-{limit} days")
        low = limit + 1
    labels.append(f"{low}+ days")
    return labels


def add_ageing(df, as_of, config):
    df = df.copy()
    limits, labels = config["ageing_bucket_limits"], bucket_labels(config)
    late = (as_of - df["due_date"]).dt.days
    is_open = df["outstanding_amount"] > 0
    df["days_overdue"] = late.where(is_open & (late > 0), 0).astype(int)

    def status(days_late, open_):
        if not open_:
            return "Paid"
        if days_late > 0:
            return "Overdue"
        return "Due Soon" if -days_late <= config["due_soon_days"] else "Not Yet Due"

    def bucket(days, open_):
        if not open_:
            return ""
        if days <= 0:
            return labels[0]
        for position, limit in enumerate(limits, start=1):
            if days <= limit:
                return labels[position]
        return labels[-1]

    df["status"] = [status(d, o) for d, o in zip(late, is_open)]
    df["ageing_bucket"] = [bucket(d, o) for d, o in zip(df["days_overdue"], is_open)]
    df["partially_paid"] = ((df["amount_paid"] > 0) & is_open).map({True: "Yes", False: ""})
    rate = df["currency"].map(config["fx_rates_to_base"])
    for source, target in (("total_amount", "total_base"), ("outstanding_amount", "outstanding_base")):
        df[target] = (df[source] * rate).round(2)
    # Collected = billed minus still owed, so the three figures always reconcile.
    df["collected_base"] = (df["total_base"] - df["outstanding_base"]).round(2)
    return df


def _risk(row):
    if row["overdue"] <= 0:
        return ("Clear", "No action") if row["outstanding"] <= 0 else ("Low", "Send reminder before due date")
    if row["oldest_days_overdue"] > 180:
        return "Critical", "Escalate; consider credit hold"
    if row["oldest_days_overdue"] > 90:
        return "High", "Call and agree a payment plan"
    if row["oldest_days_overdue"] > 30:
        return "Medium", "Follow up by phone and email"
    return "Low", "Send overdue reminder"


def customer_summary(df, config):
    rows = []
    for customer_id, group in df.groupby("customer_id"):
        by_status = group.groupby("status")["outstanding_base"].sum()
        by_bucket = group.groupby("ageing_bucket")["outstanding_base"].sum()
        row = {
            "customer_id": customer_id,
            "customer_name": group["customer_name"].mode().iat[0],
            "customer_email": group["customer_email"].replace("", pd.NA).dropna().mode().get(0, ""),
            "invoices": len(group),
            "open_invoices": int((group["status"] != "Paid").sum()),
            "overdue_invoices": int((group["status"] == "Overdue").sum()),
            "paid_invoices": int((group["status"] == "Paid").sum()),
            "billed": group["total_base"].sum(),
            "collected": group["collected_base"].sum(),
            "outstanding": group["outstanding_base"].sum(),
            "overdue": by_status.get("Overdue", 0.0),
            "due_soon": by_status.get("Due Soon", 0.0),
            "not_yet_due": by_status.get("Not Yet Due", 0.0),
            **{label: by_bucket.get(label, 0.0) for label in bucket_labels(config)},
            "oldest_days_overdue": int(group["days_overdue"].max()),
            "last_reminder": group["last_reminder_date"].max(),
        }
        row["risk"], row["next_action"] = _risk(row)
        rows.append(row)
    return pd.DataFrame(rows).sort_values(["overdue", "outstanding"], ascending=False).reset_index(drop=True)


def insights(df, customers, config):
    base = config["base_currency"]
    outstanding = df["outstanding_base"].sum()
    if df.empty or outstanding <= 0:
        return ["There are no outstanding balances."]
    overdue = df.loc[df["status"] == "Overdue", "outstanding_base"].sum()
    old_limit = config["ageing_bucket_limits"][-1]
    old = df.loc[df["days_overdue"] > old_limit, "outstanding_base"].sum()
    soon = df[df["status"] == "Due Soon"]
    top = customers.head(10)["overdue"].sum()
    notes = [
        f"{overdue / outstanding:.1%} of the outstanding balance is overdue.",
        f"{old / outstanding:.1%} of the outstanding balance is more than {old_limit} days overdue.",
        f"{int((customers['overdue'] > 0).sum())} of {len(customers)} customers have overdue invoices.",
        f"{len(soon)} invoices ({base} {soon['outstanding_base'].sum():,.0f}) fall due in the next "
        f"{config['due_soon_days']} days.",
    ]
    if overdue > 0:
        first = customers.iloc[0]
        notes.append(f"The top 10 customers hold {top / overdue:.1%} of all overdue money; the largest is "
                     f"{first['customer_name']} ({base} {first['overdue']:,.0f}).")
    return notes
