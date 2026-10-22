
import json
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

EVENT_NAME = "iConnect Hackathon 2026 Registration"

# 1. Google authentication
creds = Credentials.from_authorized_user_file("token.json")

forms_service = build("forms", "v1", credentials=creds)
sheets_service = build("sheets", "v4", credentials=creds)

# 2. Aaj ka workspace select karo
with open("workspaces.json", "r", encoding="utf-8") as file:
    workspaces = json.load(file)

workspace = next(
    item for item in workspaces
    if item["event_name"] == EVENT_NAME
)

form_id = workspace["form_id"]
spreadsheet_id = workspace["spreadsheet_id"]

# 3. Form questions ki ID -> title mapping
form_data = forms_service.forms().get(
    formId=form_id
).execute()

question_map = {}

for item in form_data.get("items", []):
    question = (
        item.get("questionItem", {})
        .get("question", {})
    )

    question_id = question.get("questionId")

    if question_id:
        question_map[question_id] = item.get("title", "")

# 4. Responses fetch karo
result = forms_service.forms().responses().list(
    formId=form_id
).execute()

responses = result.get("responses", [])

print("Responses found:", len(responses))

# 5. Existing Participant IDs read karo
sheet_name = "Participants"

existing_result = sheets_service.spreadsheets().values().get(
    spreadsheetId=spreadsheet_id,
    range=f"{sheet_name}!A2:A"
).execute()

existing_ids = {
    row[0] for row in existing_result.get("values", [])
    if row
}

rows_to_add = []

for response in responses:
    response_id = response.get("responseId", "")

    # Question title -> answer
    answers = {}

    for question_id, answer_data in response.get("answers", {}).items():
        title = question_map.get(question_id, "").strip()

        values = (
            answer_data.get("textAnswers", {})
            .get("answers", [])
        )

        answers[title] = ", ".join(
            value.get("value", "") for value in values
        )

    team_name = answers.get("Team Name", "")
    team_size = answers.get("Number of Team Members", "")
    registration_id = response_id
    team_id = response_id

    # 6. Har member ka separate record
    for member_no in range(1, 5):
        prefix = (
            "Team Leader" if member_no == 1
            else f"Member {member_no}"
        )

        full_name = answers.get(
            f"{prefix} Full Name", ""
        )
        email = answers.get(
            f"{prefix} Email Address", ""
        )
        phone = answers.get(
            f"{prefix} Phone Number", ""
        )
        college = answers.get(
            f"{prefix} College/Institution", ""
        )
        department = answers.get(
            f"{prefix} Department/Branch", ""
        )
        year = answers.get(
            f"{prefix} Year of Study", ""
        )

        # Optional member ke empty details skip karo
        if member_no > 1 and not any([
            full_name, email, phone, college,
            department, year
        ]):
            continue

        participant_id = f"{response_id}_M{member_no}"

        if participant_id in existing_ids:
            continue

        # Participant ID, Event Name, Registration ID,
        # Team ID, Team Name, Role, Full Name, Email,
        # Phone, College, Department, Year, Status
        row = [
            participant_id,
            EVENT_NAME,
            registration_id,
            team_id,
            team_name,
            "Team Leader" if member_no == 1
            else f"Member {member_no}",
            full_name,
            email,
            phone,
            college,
            department,
            year,
            "Registered"
        ]

        rows_to_add.append(row)
        existing_ids.add(participant_id)

# 7. Google Sheet mein append karo
if rows_to_add:
    sheets_service.spreadsheets().values().append(
        spreadsheetId=spreadsheet_id,
        range=f"{sheet_name}!A:M",
        valueInputOption="RAW",
        insertDataOption="INSERT_ROWS",
        body={"values": rows_to_add}
    ).execute()

    print("Participant rows added:", len(rows_to_add))
else:
    print("No new participant rows to add.")

print("Sync complete.")
