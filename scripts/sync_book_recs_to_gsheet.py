"""
Sync book_recommendations_collapsed.csv to Google Sheets.

Mode: WIPE the worksheet, then write fresh from CSV. Cover rendered
via =IMAGE(url). Goodreads col is a =HYPERLINK() to the search page.
Row height and cover/title column widths set post-write for readability.

Setup (one-time):
  pip install -r requirements.txt

Run:
  python3 scripts/sync_book_recs_to_gsheet.py
"""

import csv
import sys
from pathlib import Path
from urllib.parse import quote_plus

import gspread

from oauth import get_credentials

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SHEET_URL = "https://docs.google.com/spreadsheets/d/1fN5xyOWX-XWGr0WQDpAwfdN8r_CYZKSjy-UIiSlZUc4/edit"
WORKSHEET_NAME = "book_recommendations_v2"
CSV_PATH = DATA / "book_recommendations_collapsed.csv"

# Column layout in sheet (left to right)
SHEET_COLUMNS = ["date", "title", "author", "recommender", "context", "genre", "cover", "goodreads"]
COL_INDEX = {name: i for i, name in enumerate(SHEET_COLUMNS)}  # 0-based

ROW_HEIGHT_PX = 200
COLUMN_WIDTHS = {
    "date": 90,
    "title": 220,
    "author": 160,
    "recommender": 200,
    "context": 380,
    "genre": 180,
    "cover": 160,
    "goodreads": 100,
}


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def goodreads_url(title: str, author: str) -> str:
    q = " ".join(p for p in (title, author) if p).strip()
    return f"https://www.goodreads.com/search?q={quote_plus(q)}"


def build_sheet_row(rec: dict[str, str]) -> list[str]:
    title = rec.get("title", "")
    author = rec.get("author", "")
    cover_url = rec.get("cover_url", "").strip()
    cover_cell = f'=IMAGE("{cover_url}", 1)' if cover_url else ""
    gr_cell = f'=HYPERLINK("{goodreads_url(title, author)}", "Goodreads")' if title else ""
    return [
        rec.get("date", ""),
        title,
        author,
        rec.get("recommender", ""),
        rec.get("context", ""),
        rec.get("genre", ""),
        cover_cell,
        gr_cell,
    ]


def ensure_worksheet(sh: gspread.Spreadsheet) -> gspread.Worksheet:
    try:
        ws = sh.worksheet(WORKSHEET_NAME)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=WORKSHEET_NAME, rows=100, cols=len(SHEET_COLUMNS))
        print(f"Created worksheet '{WORKSHEET_NAME}'")
    return ws


def apply_dimensions(ws: gspread.Worksheet, num_data_rows: int) -> None:
    """Set column widths and row heights for the data range."""
    requests = []
    # Column widths
    for name, px in COLUMN_WIDTHS.items():
        idx = COL_INDEX[name]
        requests.append({
            "updateDimensionProperties": {
                "range": {
                    "sheetId": ws.id,
                    "dimension": "COLUMNS",
                    "startIndex": idx,
                    "endIndex": idx + 1,
                },
                "properties": {"pixelSize": px},
                "fields": "pixelSize",
            }
        })
    # Data rows (skip header row 0)
    if num_data_rows > 0:
        requests.append({
            "updateDimensionProperties": {
                "range": {
                    "sheetId": ws.id,
                    "dimension": "ROWS",
                    "startIndex": 1,
                    "endIndex": 1 + num_data_rows,
                },
                "properties": {"pixelSize": ROW_HEIGHT_PX},
                "fields": "pixelSize",
            }
        })
    # Wrap text in context col so long ' | '-joined contexts read well
    ctx_idx = COL_INDEX["context"]
    requests.append({
        "repeatCell": {
            "range": {
                "sheetId": ws.id,
                "startColumnIndex": ctx_idx,
                "endColumnIndex": ctx_idx + 1,
            },
            "cell": {"userEnteredFormat": {"wrapStrategy": "WRAP", "verticalAlignment": "TOP"}},
            "fields": "userEnteredFormat.wrapStrategy,userEnteredFormat.verticalAlignment",
        }
    })
    # Vertical-center other cells so covers look right
    requests.append({
        "repeatCell": {
            "range": {"sheetId": ws.id, "startRowIndex": 1},
            "cell": {"userEnteredFormat": {"verticalAlignment": "MIDDLE"}},
            "fields": "userEnteredFormat.verticalAlignment",
        }
    })
    # Freeze header row
    requests.append({
        "updateSheetProperties": {
            "properties": {"sheetId": ws.id, "gridProperties": {"frozenRowCount": 1}},
            "fields": "gridProperties.frozenRowCount",
        }
    })
    ws.spreadsheet.batch_update({"requests": requests})


def main() -> int:
    if not CSV_PATH.exists():
        print(f"CSV not found: {CSV_PATH}", file=sys.stderr)
        print("Hint: run `python3 collapse_recs.py` first.", file=sys.stderr)
        return 1

    rows = load_csv(CSV_PATH)
    print(f"CSV: {len(rows)} collapsed books")

    creds = get_credentials()
    gc = gspread.authorize(creds)
    sh = gc.open_by_url(SHEET_URL)
    ws = ensure_worksheet(sh)

    # Wipe + rewrite from scratch (collapsed schema is incompatible with old)
    print("Wiping worksheet…")
    ws.clear()
    ws.update("A1", [SHEET_COLUMNS], value_input_option="RAW")

    sheet_rows = [build_sheet_row(r) for r in rows]
    print(f"Writing {len(sheet_rows)} rows…")
    ws.append_rows(sheet_rows, value_input_option="USER_ENTERED")

    apply_dimensions(ws, len(sheet_rows))
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
