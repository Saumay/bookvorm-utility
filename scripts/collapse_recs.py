"""
Collapse book_recommendations_full.csv by (title, author).

Same book recommended by multiple people / on multiple dates becomes
one row. Recommenders comma-listed, contexts ' | '-joined, earliest
date kept. cover_url and genre preserved from first non-empty.

Input:  book_recommendations_full.csv
Output: book_recommendations_collapsed.csv
"""

import csv
import sys
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SRC = DATA / "book_recommendations_full.csv"
DST = DATA / "book_recommendations_collapsed.csv"


def group_key(row: dict[str, str]) -> tuple[str, str]:
    return (row.get("title", "").strip().lower(), row.get("author", "").strip().lower())


def main() -> int:
    if not SRC.exists():
        print(f"Not found: {SRC}", file=sys.stderr)
        return 1

    with SRC.open(newline="") as f:
        rows = list(csv.DictReader(f))
    print(f"Input: {len(rows)} rows")

    groups: dict[tuple[str, str], dict] = OrderedDict()
    for r in rows:
        k = group_key(r)
        if not k[0]:
            continue
        if k not in groups:
            groups[k] = {
                "date": r.get("date", ""),
                "title": r.get("title", ""),
                "author": r.get("author", ""),
                "recommenders": [],
                "contexts": [],
                "cover_url": r.get("cover_url", ""),
                "genre": r.get("genre", ""),
            }
        g = groups[k]
        if r.get("date") and (not g["date"] or r["date"] < g["date"]):
            g["date"] = r["date"]
        rec = r.get("recommender", "").strip()
        if rec and rec not in g["recommenders"]:
            g["recommenders"].append(rec)
        ctx = r.get("context", "").strip()
        if ctx and ctx not in g["contexts"]:
            g["contexts"].append(ctx)
        if not g["cover_url"] and r.get("cover_url"):
            g["cover_url"] = r["cover_url"]
        if not g["genre"] and r.get("genre"):
            g["genre"] = r["genre"]

    out_rows = []
    for g in groups.values():
        out_rows.append({
            "date": g["date"],
            "title": g["title"],
            "author": g["author"],
            "recommender": ", ".join(g["recommenders"]),
            "context": " | ".join(g["contexts"]),
            "cover_url": g["cover_url"],
            "genre": g["genre"],
        })

    out_rows.sort(key=lambda r: (r["date"], r["title"].lower()))

    with DST.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "title", "author", "recommender", "context", "cover_url", "genre"])
        w.writeheader()
        w.writerows(out_rows)

    print(f"Output: {len(out_rows)} unique books → {DST.name}")
    multi = sum(1 for r in out_rows if "," in r["recommender"])
    print(f"  ({multi} books with 2+ recommenders)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
