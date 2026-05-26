"""
Shared Google OAuth credential handling for sync scripts.

Reads client_secret*.json from the repo root and caches the token to
.gspread_token.json at the repo root. First run pops a browser for consent;
subsequent runs reuse / refresh the token silently. Both files are gitignored.
"""

import json
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

ROOT = Path(__file__).resolve().parent.parent
TOKEN_PATH = ROOT / ".gspread_token.json"
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]


def find_client_secret() -> Path:
    matches = list(ROOT.glob("client_secret*.json"))
    if not matches:
        sys.exit("No client_secret*.json found at repo root.")
    if len(matches) > 1:
        sys.exit(f"Multiple client_secret files: {[m.name for m in matches]}")
    return matches[0]


def get_credentials() -> Credentials:
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
        if creds.valid:
            return creds
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            TOKEN_PATH.write_text(creds.to_json())
            return creds

    raw = json.loads(find_client_secret().read_text())
    if "installed" in raw:
        config = raw
    elif "web" in raw:
        web = dict(raw["web"])
        web.setdefault("redirect_uris", ["http://localhost"])
        config = {"installed": web}
    else:
        sys.exit("client_secret JSON missing 'installed' or 'web' key")

    flow = InstalledAppFlow.from_client_config(config, scopes=SCOPES)
    creds = flow.run_local_server(port=0, open_browser=True)
    TOKEN_PATH.write_text(creds.to_json())
    return creds
