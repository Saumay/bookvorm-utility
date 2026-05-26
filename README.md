# bookvorm-utility

Utility scripts for the BooKVorm book club: WhatsApp chat extraction → Google Sheets sync with covers and genres.

## Layout

```
.
├── scripts/                  # Python utilities
│   ├── collapse_recs.py            # Collapse full recs CSV by (title, author)
│   ├── fetch_covers.py             # Enrich CSV with cover URLs + genres (OpenLibrary → Google Books)
│   ├── oauth.py                    # Shared Google OAuth credential handling
│   ├── sync_book_recs_to_gsheet.py # Sync collapsed recs → Google Sheets (WIPE + rewrite)
│   └── sync_to_gsheet.py           # Sync prequels/sequels frenzy → Google Sheets (APPEND, dedup)
├── data/                     # CSV / JSON working data (committed)
│   ├── book_recommendations.csv
│   ├── book_recommendations_full.csv
│   ├── book_recommendations_collapsed.csv
│   ├── covers_cache.json
│   ├── inferred_genres.json
│   ├── missing_covers.csv
│   └── prequels_sequels_frenzy.csv
├── raw/                      # Local-only raw sources (gitignored)
│   ├── WhatsApp Chat with BooKVorm  Books/
│   ├── WhatsApp Chat with BooKVorm  Books.zip
│   └── _archived_whatsapp_chat_partial/
├── requirements.txt
└── .gitignore
```

Secrets (`client_secret*.json`, `.gspread_token.json`) live at repo root and are gitignored.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Drop your Google Cloud OAuth client JSON at the repo root as `client_secret*.json` (Desktop or Web type).

## Typical flow

```bash
# 1. Enrich the full recs CSV with covers and genres
python3 scripts/fetch_covers.py

# 2. Collapse per (title, author)
python3 scripts/collapse_recs.py

# 3. Push to Google Sheets
python3 scripts/sync_book_recs_to_gsheet.py
python3 scripts/sync_to_gsheet.py        # for the prequels/sequels worksheet
```

First sync run opens a browser for OAuth consent; the token is cached at `.gspread_token.json` and reused thereafter.
