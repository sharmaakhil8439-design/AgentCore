
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/forms.body",
    "https://www.googleapis.com/auth/forms.responses.readonly",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/spreadsheets",
]


def main():
    flow = InstalledAppFlow.from_client_secrets_file(
        "credentials.json",
        SCOPES,
    )

    creds = flow.run_local_server(
        port=0,
        open_browser=True,
    )

    with open("token.json", "w", encoding="utf-8") as file:
        file.write(creds.to_json())

    build("forms", "v1", credentials=creds)
    build("sheets", "v4", credentials=creds)

    print("Google OAuth successful!")
    print("Forms API and Sheets API connected.")


if __name__ == "__main__":
    main()
