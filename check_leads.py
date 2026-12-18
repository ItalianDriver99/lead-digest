import csv
import io
import os
import sys
from datetime import date, datetime
from urllib.parse import quote

import requests

SHEET_ID = "1-ZLZsp5yF4oan04zxoWvgguz_IumUFK1bRauHJLmEog"
BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

SHEETS = ["DE/FR/NL", "Europe"]

# Column indices (0-based)
COL_DATE = 0
COL_NAME = 1
COL_COUNTRY = 2
COL_TYPE = 3
COL_ACQUIRED = 5
COL_STATUS = 10


def fetch_sheet(sheet_name: str) -> list[list[str]]:
    url = (
        f"https://docs.google.com/spreadsheets/d/{SHEET_ID}"
        f"/gviz/tq?tqx=out:csv&sheet={quote(sheet_name)}"
    )
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    return list(csv.reader(io.StringIO(r.text)))


def parse_row_date(row: list[str]) -> date | None:
    """Parse a row's date cell (DD/MM or DD/MM/YYYY) into a date object."""
    raw = row[COL_DATE].strip() if row else ""
    for fmt in ("%d/%m/%Y", "%d/%m"):
        try:
            d = datetime.strptime(raw, fmt)
            if fmt == "%d/%m":
                d = d.replace(year=date.today().year)
            return d.date()
        except ValueError:
            continue
    return None


def get_leads_since(rows: list[list[str]], since: date) -> list[list[str]]:
    today = date.today()
    leads = []
    for row in rows[1:]:  # skip header
        d = parse_row_date(row)
        if d is not None and since <= d <= today:
            leads.append(row)
    return leads


def get_today_leads(rows: list[list[str]]) -> list[list[str]]:
    today = date.today().strftime("%d/%m")
    leads = []
    for row in rows[1:]:  # skip header
        if row and row[COL_DATE].strip() == today:
            leads.append(row)
    return leads


def esc(text: str) -> str:
    """Escape HTML special characters for Telegram HTML parse mode."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def format_lead(row: list[str]) -> str:
    def col(i: int) -> str:
        return row[i].strip() if len(row) > i else ""

    parts = [esc(p) for p in [col(COL_NAME), col(COL_COUNTRY), col(COL_TYPE), col(COL_ACQUIRED)] if p]
    line = " | ".join(parts)
    status = col(COL_STATUS)
    if status:
        line += f"\n  <i>{esc(status)}</i>"
    return line


MAX_TG_LENGTH = 4096


def send_telegram(text: str) -> None:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    # Split into chunks if message exceeds Telegram's limit
    chunks = [text[i:i + MAX_TG_LENGTH] for i in range(0, len(text), MAX_TG_LENGTH)]
    for chunk in chunks:
        r = requests.post(
            url,
            json={"chat_id": CHAT_ID, "text": chunk, "parse_mode": "HTML"},
            timeout=30,
        )
        if not r.ok:
            print(f"Telegram error {r.status_code}: {r.text}")
        r.raise_for_status()


def main() -> None:
    # Optional: SINCE_DATE env var or --since CLI arg (format: DD/MM/YYYY)
    since_date: date | None = None
    since_raw = os.environ.get("SINCE_DATE", "")
    if not since_raw and "--since" in sys.argv:
        idx = sys.argv.index("--since")
        if idx + 1 < len(sys.argv):
            since_raw = sys.argv[idx + 1]
    if since_raw:
        try:
            since_date = datetime.strptime(since_raw.strip(), "%d/%m/%Y").date()
        except ValueError:
            print(f"Invalid SINCE_DATE format '{since_raw}'. Expected DD/MM/YYYY.")
            sys.exit(1)

    today_str = date.today().strftime("%d/%m/%Y")
    results: dict[str, list[list[str]]] = {}
    total = 0

    for sheet in SHEETS:
        rows = fetch_sheet(sheet)
        if since_date:
            leads = get_leads_since(rows, since_date)
        else:
            leads = get_today_leads(rows)
        results[sheet] = leads
        total += len(leads)

    if since_date:
        since_str = since_date.strftime("%d/%m/%Y")
        header = f"<b>Lead Report — {since_str} to {today_str}</b>\n"
    else:
        header = f"<b>Daily Lead Report — {today_str}</b>\n"

    lines = [header]

    for sheet, leads in results.items():
        count = len(leads)
        noun = "lead" if count == 1 else "leads"
        lines.append(f"<b>{esc(sheet)}</b> ({count} new {noun})")
        if leads:
            for lead in leads:
                date_col = lead[COL_DATE].strip() if lead else ""
                prefix = f"[{esc(date_col)}] " if since_date and date_col else ""
                lines.append(f"• {prefix}{format_lead(lead)}")
        else:
            lines.append("  No new leads.")
        lines.append("")

    noun = "lead" if total == 1 else "leads"
    lines.append(f"<b>Total: {total} new {noun}</b>")

    send_telegram("\n".join(lines))
    print(f"Done. {total} leads found.")


if __name__ == "__main__":
    main()
