
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


TOKEN_FILE = Path("token.json")

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]


def main():
    if not TOKEN_FILE.exists():
        print("token.json missing. Run google_auth_test.py first.")
        return

    creds = Credentials.from_authorized_user_file(
        str(TOKEN_FILE),
        scopes=SCOPES,
    )

    if not creds.valid:
        print("Credentials expired or invalid. Re-authorize first.")
        return

    sheets = build("sheets", "v4", credentials=creds)

    # Create a new spreadsheet
    spreadsheet = sheets.spreadsheets().create(
        body={
            "properties": {
                "title": "iConnect Form AI - Data Manager"
            },
            "sheets": [
                {"properties": {"title": "Participants"}},
                {"properties": {"title": "Dashboard"}},
                {"properties": {"title": "Sync Log"}},
            ],
        }
    ).execute()

    spreadsheet_id = spreadsheet["spreadsheetId"]

    # Prepare participant-level data columns
    participant_headers = [[
        "Participant ID",
        "Event Name",
        "Registration ID",
        "Team ID",
        "Team Name",
        "Role",
        "Full Name",
        "Email",
        "Phone",
        "College",
        "Department",
        "Year",
        "Registration Status",
    ]]

    dashboard_values = [
        ["iConnect Form AI - Data Manager"],
        ["Metric", "Value"],
        ["Total Participants", "=COUNTA(Participants!A2:A)"],
        ["Unique Teams", '=IFERROR(COUNTUNIQUE(FILTER(Participants!D2:D,Participants!D2:D<>"")),0)'],
        ["Unique Emails", '=IFERROR(COUNTUNIQUE(FILTER(Participants!H2:H,Participants!H2:H<>"")),0)'],
    ]

    sheets.spreadsheets().values().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={
            "valueInputOption": "USER_ENTERED",
            "data": [
                {
                    "range": "Participants!A1",
                    "values": participant_headers,
                },
                {
                    "range": "Dashboard!A1",
                    "values": dashboard_values,
                },
                {
                    "range": "Sync Log!A1",
                    "values": [[
                        "Timestamp",
                        "Event Name",
                        "Records Synced",
                        "Status",
                        "Details",
                    ]],
                },
            ],
        },
    ).execute()

    print("\nData Manager spreadsheet created!")
    print(
        "Spreadsheet URL:",
        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit",
    )


if __name__ == "__main__":
    main()
