"""Self-contained interactive HTML dashboard (works offline, no CDN)."""
import json
from pathlib import Path

from .ageing import bucket_labels

TEMPLATE = Path(__file__).with_name("template.html")


def write_dashboard(path, df, customers, notes, as_of, config):
    fields = ["invoice_id", "customer_id", "customer_name", "customer_email", "invoice_date", "due_date",
              "days_overdue", "ageing_bucket", "status", "partially_paid", "currency",
              "outstanding_amount", "total_base", "outstanding_base", "collected_base", "country",
              "review_flag"]
    data = df[fields].copy()
    for column in ("invoice_date", "due_date"):
        data[column] = data[column].dt.strftime("%Y-%m-%d").fillna("")
    payload = {
        "asOf": as_of.strftime("%d %b %Y"),
        "base": config["base_currency"],
        "rates": config["fx_rates_to_base"],
        "buckets": bucket_labels(config),
        "dueSoonDays": config["due_soon_days"],
        "notes": notes,
        "invoices": data.to_dict(orient="records"),
    }
    # "<" is escaped so text from the CSV can never close the script tag.
    text = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
    path.write_text(TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", text), encoding="utf-8")
