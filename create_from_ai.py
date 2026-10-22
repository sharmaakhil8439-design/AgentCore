
import json
import urllib.request
import urllib.error
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


TOKEN_FILE = Path("token.json")
API_URL = "http://127.0.0.1:8000/generate-form"

SCOPES = [
    "https://www.googleapis.com/auth/forms.body",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/spreadsheets",
]


def generate_blueprint():
    event_data = {
        "event_name": "iConnect Hackathon",
        "event_type": "Hackathon",
        "max_participants": 100,
        "deadline": "2026-11-15",
        "collect_team_details": True,
        "team_size_min": 2,
        "team_size_max": 4,
    }

    request = urllib.request.Request(
        API_URL,
        data=json.dumps(event_data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=120) as response:
        result = json.loads(response.read().decode("utf-8"))

    return result["blueprint"]


def create_question(question):
    label = question["label"]
    question_type = question["type"]
    required = question.get("required", False)

    # Text-based questions
    if question_type in ("short_answer", "email", "phone", "number"):
        return {
            "title": label,
            "questionItem": {
                "question": {
                    "required": required,
                    "textQuestion": {"paragraph": False},
                }
            },
        }

    if question_type == "paragraph":
        return {
            "title": label,
            "questionItem": {
                "question": {
                    "required": required,
                    "textQuestion": {"paragraph": True},
                }
            },
        }

    # Google Forms requires choices for choice-based questions.
    key = question.get("key", "").lower()

    if "year" in key:
        options = [
            "1st Year", "2nd Year", "3rd Year",
            "4th Year", "Other"
        ]
    elif "track" in key:
        options = [
            "AI/ML", "Web Development",
            "Cybersecurity", "Open Innovation"
        ]
    elif "referral" in key:
        options = [
            "College/Society",
            "Social Media",
            "Friend",
            "Other"
        ]
    else:
        options = ["Option 1", "Option 2", "Other"]

    choice_types = {
        "dropdown": "DROP_DOWN",
        "multiple_choice": "RADIO",
        "checkbox": "CHECKBOX",
    }

    if question_type in choice_types:
        return {
            "title": label,
            "questionItem": {
                "question": {
                    "required": required,
                    "choiceQuestion": {
                        "type": choice_types[question_type],
                        "options": [{"value": option} for option in options],
                    },
                }
            },
        }

    raise ValueError(f"Unsupported question type: {question_type}")


def main():
    if not TOKEN_FILE.exists():
        print("token.json missing. Run google_auth_test.py first.")
        return

    # Get the AI-generated blueprint
    blueprint = generate_blueprint()

    creds = Credentials.from_authorized_user_file(
        str(TOKEN_FILE),
        scopes=SCOPES,
    )

    if not creds.valid:
        print("Google credentials are expired or invalid.")
        print("Run google_auth_test.py again to re-authorize.")
        return

    forms_service = build("forms", "v1", credentials=creds)

    # Create an empty Google Form
    form = forms_service.forms().create(
        body={
            "info": {
                "title": blueprint["form_title"],
                "documentTitle": blueprint["form_title"],
            }
        }
    ).execute()

    form_id = form["formId"]

    requests = []
    index = 0

    # Add sections and their questions in order
    for section in blueprint["sections"]:
        requests.append({
            "createItem": {
                "item": {
                    "title": section["title"],
                    "pageBreakItem": {},
                },
                "location": {"index": index},
            }
        })
        index += 1

        for question in section["questions"]:
            requests.append({
                "createItem": {
                    "item": create_question(question),
                    "location": {"index": index},
                }
            })
            index += 1

    # Add the description and all items
    requests.insert(0, {
        "updateFormInfo": {
            "info": {
                "description": blueprint["description"],
            },
            "updateMask": "description",
        }
    })

    # Apply the requests to the newly created form
    forms_service.forms().batchUpdate(
        formId=form_id,
        body={"requests": requests},
    ).execute()

    edit_url = f"https://docs.google.com/forms/d/{form_id}/edit"
    responder_url = form.get(
        "responderUri",
        f"https://docs.google.com/forms/d/{form_id}/viewform",
    )

    print("\nAI-generated Google Form created!")
    print("Edit URL:", edit_url)
    print("Responder URL:", responder_url)
    print("\nReview the form before sharing it with participants.")


if __name__ == "__main__":
    try:
        main()
    except urllib.error.URLError as exc:
        print("Could not reach FastAPI. Start it with:")
        print("uvicorn main:app --reload")
        print("Details:", exc)
    except Exception as exc:
        print("Form creation failed:", exc)
