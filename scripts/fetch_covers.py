"""
Enrich book_recommendations_full.csv with cover_url and genre columns.

For each (title, author) row, query Open Library first (no quota),
fall back to Google Books (1000/day anonymous). Cache results to
covers_cache.json so re-runs skip already-hit titles. Empty cache
hits are RETRIED — switching primary source or quota recovery just
means re-run and the gaps fill in.

Cache format: {key: {"cover": url, "genre": "Subject1, Subject2"}}
Old string-only cache entries auto-migrate on load.

Usage:
  pip install -r requirements.txt
  python3 scripts/fetch_covers.py

Inputs:  book_recommendations_full.csv  (date,title,author,recommender,context)
Outputs: book_recommendations_full.csv  (rewritten with cover_url + genre cols)
         covers_cache.json
         missing_covers.csv             (rows with no cover found)
"""

import csv
import json
import sys
import time
from pathlib import Path
from urllib.parse import quote_plus

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CSV_PATH = DATA / "book_recommendations_full.csv"
CACHE_PATH = DATA / "covers_cache.json"
MISSING_PATH = DATA / "missing_covers.csv"

OL_SEARCH = "https://openlibrary.org/search.json"
OL_COVER = "https://covers.openlibrary.org/b/id/{cover_id}-L.jpg"
GB_API = "https://www.googleapis.com/books/v1/volumes"
# OpenLibrary blocks API-style User-Agents with 403; use a browser UA.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    )
}
REQUEST_DELAY_S = 0.15
MAX_GENRES = 3  # keep genre cell short and readable


class QuotaExceeded(Exception):
    pass


def cache_key(title: str, author: str) -> str:
    return f"{title.strip().lower()}|{author.strip().lower()}"


def load_cache() -> dict[str, dict]:
    if not CACHE_PATH.exists():
        return {}
    raw = json.loads(CACHE_PATH.read_text())
    # Migrate old format (str values) → new format (dict values)
    out = {}
    for k, v in raw.items():
        if isinstance(v, str):
            out[k] = {"cover": v, "genre": ""}
        else:
            out[k] = {"cover": v.get("cover", ""), "genre": v.get("genre", "")}
    return out


def save_cache(cache: dict[str, dict]) -> None:
    CACHE_PATH.write_text(json.dumps(cache, indent=2, ensure_ascii=False))


def clean_subjects(subjects: list[str]) -> str:
    """Pick a small set of high-signal subjects, comma-joined."""
    if not subjects:
        return ""
    # Drop noisy / overly-specific / library-classification subjects
    skip_substrings = (
        "fiction in english",
        "translations",
        "accessible book",
        "protected daisy",
        "in library",
        "lending library",
        "reading level",
        "open library staff picks",
        "nyt:",
        "new york times",
        "best seller",
        "long now manual",
    )
    # Prefer short, broad genre-like subjects
    picked = []
    seen_lower = set()
    for s in subjects:
        sl = s.strip().lower()
        if not sl or sl in seen_lower:
            continue
        if any(sub in sl for sub in skip_substrings):
            continue
        if len(s) > 40:  # ignore very long descriptive subjects
            continue
        seen_lower.add(sl)
        picked.append(s.strip())
        if len(picked) >= MAX_GENRES:
            break
    return ", ".join(picked)


OL_FIELDS = "key,title,cover_i,subject,author_name"


def _ol_search_once(params: dict) -> tuple[str, list[str]]:
    params = {**params, "fields": OL_FIELDS, "limit": "5"}
    try:
        r = requests.get(OL_SEARCH, params=params, headers=HEADERS, timeout=15)
        r.raise_for_status()
        docs = r.json().get("docs", [])
    except requests.RequestException as e:
        print(f"  ! OL error for {params!r}: {e}", file=sys.stderr)
        return "", []
    cover_url = ""
    subjects: list[str] = []
    for d in docs:
        if not cover_url and d.get("cover_i"):
            cover_url = OL_COVER.format(cover_id=d["cover_i"])
        if not subjects and d.get("subject"):
            subjects = d["subject"]
        if cover_url and subjects:
            break
    return cover_url, subjects


def open_library_lookup(title: str, author: str) -> tuple[str, str]:
    """Returns (cover_url, genre). Tries multiple query variants for coverage."""
    # Build query variants in priority order
    variants: list[dict] = []
    if author:
        variants.append({"title": title, "author": author})
    variants.append({"title": title})
    # Subtitle-strip variant: 'X: Y' or 'X — Y' → just X
    short_title = title
    for sep in (":", " — ", " - "):
        if sep in short_title:
            short_title = short_title.split(sep, 1)[0].strip()
            break
    if short_title != title and short_title:
        if author:
            variants.append({"title": short_title, "author": author})
        variants.append({"title": short_title})
    # Title-only fallback (covered above) but also try `q=` free-text last
    if author:
        variants.append({"q": f"{title} {author}"})

    cover_url = ""
    subjects: list[str] = []
    for v in variants:
        c, s = _ol_search_once(v)
        if not cover_url:
            cover_url = c
        if not subjects:
            subjects = s
        if cover_url and subjects:
            break
        time.sleep(REQUEST_DELAY_S)
    return cover_url, clean_subjects(subjects)


def google_books_lookup(title: str, author: str) -> tuple[str, str]:
    """Returns (cover_url, genre). Raises QuotaExceeded on quota hit."""
    queries = []
    if title and author:
        queries.append(f"intitle:{title}+inauthor:{author}")
    if title:
        queries.append(f"intitle:{title}")
    if title or author:
        queries.append(" ".join(p for p in [title, author] if p))

    cover_url = ""
    categories: list[str] = []
    for q in queries:
        url = f"{GB_API}?q={quote_plus(q)}&maxResults=5&printType=books"
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            r.raise_for_status()
        except requests.RequestException as e:
            msg = str(e)
            if "429" in msg or "quota" in msg.lower():
                print(f"  ! Google Books quota hit; skipping remaining GB lookups", file=sys.stderr)
                raise QuotaExceeded()
            print(f"  ! GB error for {q!r}: {e}", file=sys.stderr)
            continue

        body = r.json()
        if body.get("error", {}).get("message", "").lower().startswith("quota"):
            raise QuotaExceeded()
        for item in body.get("items", []):
            vi = item.get("volumeInfo", {})
            if not cover_url:
                links = vi.get("imageLinks", {})
                for key in ("thumbnail", "smallThumbnail"):
                    if key in links:
                        cover_url = links[key].replace("http://", "https://")
                        break
            if not categories and vi.get("categories"):
                categories = vi["categories"]
            if cover_url and categories:
                break
        if cover_url and categories:
            break
        time.sleep(REQUEST_DELAY_S)
    return cover_url, clean_subjects(categories)


def main() -> int:
    if not CSV_PATH.exists():
        print(f"CSV not found: {CSV_PATH}", file=sys.stderr)
        return 1

    cache = load_cache()
    rows: list[dict[str, str]] = []
    with CSV_PATH.open(newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    if not rows:
        print("CSV is empty.", file=sys.stderr)
        return 1

    print(f"CSV: {len(rows)} rows")
    missing: list[dict[str, str]] = []
    looked_up = 0
    gb_disabled = False

    for i, row in enumerate(rows, 1):
        title = row.get("title", "").strip()
        author = row.get("author", "").strip()
        if not title:
            row["cover_url"] = ""
            row["genre"] = ""
            continue

        key = cache_key(title, author)
        entry = cache.get(key) or {"cover": "", "genre": ""}
        need_cover = not entry.get("cover")
        need_genre = not entry.get("genre")

        if not need_cover and not need_genre:
            row["cover_url"] = entry["cover"]
            row["genre"] = entry["genre"]
        else:
            cover = entry.get("cover", "")
            genre = entry.get("genre", "")
            ol_cover, ol_genre = open_library_lookup(title, author)
            if not cover:
                cover = ol_cover
            if not genre:
                genre = ol_genre
            if not cover and not gb_disabled:
                try:
                    gb_cover, gb_genre = google_books_lookup(title, author)
                    if not cover:
                        cover = gb_cover
                    if not genre:
                        genre = gb_genre
                except QuotaExceeded:
                    gb_disabled = True
            cache[key] = {"cover": cover, "genre": genre}
            row["cover_url"] = cover
            row["genre"] = genre
            looked_up += 1
            if looked_up % 25 == 0:
                save_cache(cache)
                print(f"  ...{i}/{len(rows)} processed ({looked_up} new lookups)")
            time.sleep(REQUEST_DELAY_S)

        if not row["cover_url"]:
            missing.append(row)

    save_cache(cache)
    print(f"Lookups: {looked_up} new, {len(rows) - looked_up} cached")
    print(f"Missing covers: {len(missing)} / {len(rows)}")
    genre_filled = sum(1 for r in rows if r.get("genre"))
    print(f"Genre filled:   {genre_filled} / {len(rows)}")

    # Rewrite CSV with cover_url + genre columns
    fieldnames = list(rows[0].keys())
    for col in ("cover_url", "genre"):
        if col not in fieldnames:
            fieldnames.append(col)
    with CSV_PATH.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    if missing:
        with MISSING_PATH.open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(missing)
        print(f"Wrote {MISSING_PATH.name}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
