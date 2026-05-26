"""
Sync prequels_sequels_frenzy.csv to Google Sheets.

Mode: APPEND below existing rows. Dedup by (date,time,author,entry). Preserves formatting.

Setup (one-time):
  pip install -r requirements.txt

  Place OAuth client JSON (client_secret*.json) at the repo root (Web type accepted).

Run:
  python3 scripts/sync_to_gsheet.py
  First run opens browser for consent. Token cached to .gspread_token.json at repo root.

Note:
  If credential is "Web" type, this script auto-injects http://localhost as
  redirect URI in memory. For "Desktop" type, just works.
"""

import sys
from pathlib import Path

import gspread

from oauth import get_credentials

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SHEET_URL = "https://docs.google.com/spreadsheets/d/1fN5xyOWX-XWGr0WQDpAwfdN8r_CYZKSjy-UIiSlZUc4/edit"
WORKSHEET_NAME = "prequel_sequel_frenzy"
CSV_PATH = DATA / "prequels_sequels_frenzy.csv"
KEY_COLS = (0, 1, 2, 3)  # date, time, author, entry


def load_csv_rows(path: Path) -> tuple[list[str], list[list[str]]]:
    import csv
    with path.open(newline="") as f:
        rows = list(csv.reader(f))
    return rows[0], rows[1:]


def existing_keys(ws: gspread.Worksheet) -> set[tuple[str, ...]]:
    values = ws.get_all_values()
    if len(values) <= 1:
        return set()
    keys = set()
    for row in values[1:]:
        if len(row) <= max(KEY_COLS):
            continue
        keys.add(tuple(row[i].strip() for i in KEY_COLS))
    return keys


def main() -> int:
    if not CSV_PATH.exists():
        print(f"CSV not found: {CSV_PATH}", file=sys.stderr)
        return 1

    header, rows = load_csv_rows(CSV_PATH)
    print(f"CSV: {len(rows)} data rows, {len(header)} columns")

    creds = get_credentials()
    gc = gspread.authorize(creds)
    sh = gc.open_by_url(SHEET_URL)

    try:
        ws = sh.worksheet(WORKSHEET_NAME)
    except gspread.WorksheetNotFound:
        print(f"Worksheet '{WORKSHEET_NAME}' not found", file=sys.stderr)
        return 2

    existing = existing_keys(ws)
    print(f"Sheet has {len(existing)} existing rows (by key)")

    new_rows = [
        r for r in rows
        if tuple(r[i].strip() for i in KEY_COLS) not in existing
    ]
    skipped = len(rows) - len(new_rows)
    print(f"Appending {len(new_rows)} new rows; skipping {skipped} duplicates")

    if not new_rows:
        print("Nothing to append.")
        return 0

    ws.append_rows(new_rows, value_input_option="RAW")
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
