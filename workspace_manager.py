
import json
from pathlib import Path
from datetime import datetime, timezone

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build


BASE_DIR = Path(__file__).resolve().parent
TOKEN_FILE = BASE_DIR / "token.json"
WORKSPACES_FILE = BASE_DIR / "workspaces.json"

SCOPES = [
    "https://www.googleapis.com/auth/forms.body",
    "https://www.googleapis.com/auth/forms.responses.readonly",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/spreadsheets",
]


def get_services():
    if not TOKEN_FILE.exists():
        raise RuntimeError("token.json missing. Run google_auth_test.py first.")

    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE))

    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        else:
            raise RuntimeError(
                "Google authorization needs updating. "
                "Run the OAuth setup again with the required scopes."
            )

    granted_scopes = set(creds.scopes or [])
    missing = set(SCOPES) - granted_scopes

    if missing:
        raise RuntimeError(
            "Google token is missing required scopes. "
            "Reauthorize using google_auth_test.py with the required SCOPES."
        )

    forms = build("forms", "v1", credentials=creds)
    sheets = build("sheets", "v4", credentials=creds)

    return forms, sheets


def load_workspaces():
    if not WORKSPACES_FILE.exists():
        return []

    return json.loads(WORKSPACES_FILE.read_text(encoding="utf-8"))


def save_workspaces(workspaces):
    WORKSPACES_FILE.write_text(
        json.dumps(workspaces, indent=2),
        encoding="utf-8",
    )


def create_manager_sheet(sheets, event_name):
    spreadsheet = sheets.spreadsheets().create(
        body={
            "properties": {"title": f"{event_name} - Data Manager"},
            "sheets": [
                {"properties": {"title": "Participants"}},
                {"properties": {"title": "Dashboard"}},
                {"properties": {"title": "Sync Log"}},
            ],
        }
    ).execute()

    spreadsheet_id = spreadsheet["spreadsheetId"]

    sheets.spreadsheets().values().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={
            "valueInputOption": "USER_ENTERED",
            "data": [
                {
                    "range": "Participants!A1",
                    "values": [[
                        "Participant ID", "Event Name", "Registration ID",
                        "Team ID", "Team Name", "Role", "Full Name",
                        "Email", "Phone", "College", "Department",
                        "Year", "Registration Status",
                    ]],
                },
                {
                    "range": "Dashboard!A1",
                    "values": [
                        [f"{event_name} - Data Manager"],
                        ["Metric", "Value"],
                        ["Total Participants", "=COUNTA(Participants!A2:A)"],
                        [
                            "Unique Teams",
                            '=IFERROR(COUNTUNIQUE(FILTER(Participants!D2:D,Participants!D2:D<>"")),0)',
                        ],
                    ],
                },
                {
                    "range": "Sync Log!A1",
                    "values": [[
                        "Timestamp", "Event Name",
                        "Responses Processed", "Status", "Details",
                    ]],
                },
            ],
        },
    ).execute()

    return {
        "spreadsheet_id": spreadsheet_id,
        "spreadsheet_url": (
            f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit"
        ),
    }


def create_workspace_for_form(form_id, event_name):
    """Create and save a Data Manager workspace for a Google Form."""

    workspaces = load_workspaces()

    # Prevent duplicate sheets if this form is processed again.
    existing = next(
        (item for item in workspaces if item.get("form_id") == form_id),
        None,
    )

    if existing:
        return existing

    _, sheets = get_services()
    sheet_info = create_manager_sheet(sheets, event_name)

    record = {
        "event_name": event_name,
        "form_id": form_id,
        "form_edit_url": (
            f"https://docs.google.com/forms/d/{form_id}/edit"
        ),
        "spreadsheet_id": sheet_info["spreadsheet_id"],
        "spreadsheet_url": sheet_info["spreadsheet_url"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "sync_enabled": False,
    }

    workspaces.append(record)
    save_workspaces(workspaces)

    return record


def main():
    forms, _ = get_services()
    form_id = input("Paste the Google Form ID: ").strip()

    if not form_id:
        print("Form ID is required.")
        return

    form = forms.forms().get(formId=form_id).execute()
    event_name = form.get("info", {}).get("title", "iConnect Event")

    record = create_workspace_for_form(form_id, event_name)

    print("\nWorkspace ready!")
    print("Form:", record["form_edit_url"])
    print("Data Manager Sheet:", record["spreadsheet_url"])


if __name__ == "__main__":
    main()
