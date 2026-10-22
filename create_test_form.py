
import json
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


def main():
    token_path = Path("token.json")

    if not token_path.exists():
        print("token.json missing. Pehle google_auth_test.py run karo.")
        return

    creds = Credentials.from_authorized_user_file(
        str(token_path),
        scopes=[
            "https://www.googleapis.com/auth/forms.body",
            "https://www.googleapis.com/auth/drive.file",
            "https://www.googleapis.com/auth/spreadsheets",
        ],
    )

    forms_service = build("forms", "v1", credentials=creds)

    # Create a new, editable Google Form
    form = forms_service.forms().create(
        body={
            "info": {
                "title": "iConnect Form AI - Test Registration",
                "documentTitle": "iConnect Form AI - Test Registration",
            }
        }
    ).execute()

    form_id = form["formId"]

    # Add a required short-answer question
    forms_service.forms().batchUpdate(
        formId=form_id,
        body={
            "requests": [
                {
                    "createItem": {
                        "item": {
                            "title": "Participant Full Name",
                            "questionItem": {
                                "question": {
                                    "required": True,
                                    "textQuestion": {
                                        "paragraph": False
                                    },
                                }
                            },
                        },
                        "location": {"index": 0},
                    }
                }
            ]
        },
    ).execute()

    edit_url = f"https://docs.google.com/forms/d/{form_id}/edit"
    responder_url = form.get(
        "responderUri",
        f"https://docs.google.com/forms/d/{form_id}/viewform",
    )

    print("\nGoogle Form created successfully!")
    print("Edit URL:", edit_url)
    print("Responder URL:", responder_url)


if __name__ == "__main__":
    main()
