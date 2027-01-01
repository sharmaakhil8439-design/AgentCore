
import os
import json
import re
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ValidationError

from google import genai
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from workspace_manager import create_workspace_for_form
from rag import (
    DEFAULT_INDEX_DIR,
    DEFAULT_PDF_DIR,
    LocalVectorStore,
    build_form_query,
    build_rag_index,
    format_rag_context,
    retrieve_relevant_chunks,
)


# =========================================
# 1. INITIAL SETUP
# =========================================

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

app = FastAPI(title="AgentCore")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

api_key = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=api_key) if api_key else None

TOKEN_FILE = BASE_DIR / "token.json"

_rag_store: LocalVectorStore | None = None


def get_rag_store(force_reload: bool = False) -> LocalVectorStore | None:
    """Load and cache the persisted RAG vector store, or return None if absent."""
    global _rag_store
    if not LocalVectorStore.exists(DEFAULT_INDEX_DIR):
        _rag_store = None
        return None
    if force_reload or _rag_store is None:
        _rag_store = LocalVectorStore.load(DEFAULT_INDEX_DIR)
    return _rag_store


# =========================================
# 2. REQUEST AND BLUEPRINT MODELS
# =========================================

class EventRequest(BaseModel):
    event_name: str
    event_type: str = "Hackathon"
    max_participants: int = Field(default=100, ge=1)
    deadline: str = ""
    collect_team_details: bool = True
    team_size_min: int = Field(default=2, ge=1)
    team_size_max: int = Field(default=4, ge=1)
    use_rag: bool = True
    rag_top_k: int = Field(default=5, ge=1, le=10)


class RagRetrieveRequest(BaseModel):
    query: str = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=15)
    min_score: float = Field(default=0.0, ge=-1.0, le=1.0)


class FormQuestion(BaseModel):
    key: str
    label: str
    type: str
    required: bool = False
    data_role: str = "participant"


class FormSection(BaseModel):
    title: str
    questions: list[FormQuestion]


class FormBlueprint(BaseModel):
    event_name: str
    form_title: str
    description: str
    registration_type: str
    team_size_min: int
    team_size_max: int
    sections: list[FormSection]


class CreateFormRequest(BaseModel):
    blueprint: FormBlueprint


# =========================================
# 3. HOME ROUTE
# =========================================

@app.get("/")
def home():
    return {
        "message": "AgentCore",
        "status": "Backend is running",
    }


# =========================================
# 4. GENERATE AI BLUEPRINT
# =========================================

@app.post("/generate-form")
def generate_form(request: EventRequest):

    if not client:
        raise HTTPException(
            status_code=500,
            detail="GEMINI_API_KEY missing. Check your .env file.",
        )

    if (
        request.collect_team_details
        and request.team_size_min > request.team_size_max
    ):
        raise HTTPException(
            status_code=400,
            detail="Minimum team size cannot exceed maximum team size.",
        )

    registration_type = (
        "team" if request.collect_team_details else "individual"
    )

    min_size = (
        request.team_size_min if request.collect_team_details else 1
    )
    max_size = (
        request.team_size_max if request.collect_team_details else 1
    )

    rag_info: dict = {
        "used": False,
        "status": "disabled" if not request.use_rag else "index_not_built",
        "sources": [],
    }
    rag_context = ""

    if request.use_rag:
        rag_store = get_rag_store()
        if rag_store is not None:
            try:
                rag_query = build_form_query(
                    event_name=request.event_name,
                    event_type=request.event_type,
                    registration_type=registration_type,
                    team_size_min=min_size,
                    team_size_max=max_size,
                )
                retrieved = retrieve_relevant_chunks(
                    query=rag_query,
                    top_k=request.rag_top_k,
                    store=rag_store,
                    client=client,
                )
                rag_context = format_rag_context(retrieved)
                if rag_context:
                    rag_info = {
                        "used": True,
                        "status": "ok",
                        "sources": [
                            {
                                "chunk_id": item.get("chunk_id"),
                                "source_file": item.get("source_file"),
                                "page_number": item.get("page_number"),
                                "score": item.get("score"),
                            }
                            for item in retrieved
                        ],
                    }
                else:
                    rag_info["status"] = "no_matches"
            except Exception as rag_exc:
                print("RAG retrieval warning:", repr(rag_exc), flush=True)
                rag_info["status"] = "retrieval_error"

    reference_block = ""
    if rag_context:
        reference_block = f"""
Reference examples retrieved from past event forms (use these for inspiration
on useful sections, question phrasing, and domain-specific fields ? do NOT copy
unrelated event names, old dates, organizers, or external links):

{rag_context}
"""

    prompt = f"""
You are an expert Google Forms designer for AgentCore.

Create a registration form blueprint for this event.

Event name: {request.event_name}
Event type: {request.event_type}
Maximum participants: {request.max_participants}
Registration deadline: {request.deadline or "Not specified"}
Registration type: {registration_type}
Minimum team size: {min_size}
Maximum team size: {max_size}
{reference_block}

Requirements:
1. Treat the provided REFERENCE DOCUMENT CONTEXT as the primary source of truth.
2. Reproduce registration fields found in the source documents. Do not replace them with generic questions.
3. Do not invent questions unless explicitly supported by the source context or required by the user's event configuration.
4. Preserve participant fields such as name, email, phone, roll number, course, department, college/university, and year wherever they appear in the source.
5. For team registration, include separate details for the team leader and every team member.
6. Preserve conditional team-size logic. Collect Member 2 details and collect Member 3 details only when team size is 3.
7. Preserve source question labels and required/optional status wherever identifiable.
8. Preserve dropdown and multiple-choice options from the reference context. Never invent source-specific options.
9. Use unique machine-readable keys for every question.
10. Use data_role: event, team, or participant.
11. Use only these question types: short_answer, paragraph, email, phone, number, dropdown, multiple_choice, checkbox.
12. Organize questions into meaningful sections.
13. Do not omit important source fields merely to make the form shorter.
14. If the reference context does not contain enough information, use reasonable defaults only for non-source-specific fields.
15. Return only valid JSON without Markdown fences.
16. Do not claim that a Google Form has already been created.

Return this structure:
{{
  "event_name": "Event name",
  "form_title": "Registration form title",
  "description": "Form description",
  "registration_type": "{registration_type}",
  "team_size_min": {min_size},
  "team_size_max": {max_size},
  "sections": [
    {{
      "title": "Section title",
      "questions": [
        {{
          "key": "participant_name",
          "label": "Participant Full Name",
          "type": "short_answer",
          "required": true,
          "data_role": "participant"
        }}
      ]
    }}
  ]
}}
"""

    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash",
            contents=prompt,
        )

        if not response.text:
            raise HTTPException(
                status_code=502,
                detail="Gemini returned an empty response.",
            )

        raw_text = response.text.strip()

        if raw_text.startswith("```"):
            lines = raw_text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            raw_text = "\n".join(lines)

        try:
            blueprint = FormBlueprint.model_validate(
                json.loads(raw_text)
            )
        except (json.JSONDecodeError, ValidationError) as exc:
            raise HTTPException(
                status_code=502,
                detail="Gemini returned an invalid form blueprint.",
            ) from exc

        allowed_types = {
            "short_answer", "paragraph", "email", "phone", "number",
            "dropdown", "multiple_choice", "checkbox",
        }

        keys = set()

        for section in blueprint.sections:
            for question in section.questions:
                if question.type not in allowed_types:
                    raise HTTPException(
                        status_code=502,
                        detail=f"Unsupported question type: {question.type}",
                    )

                if question.key in keys:
                    raise HTTPException(
                        status_code=502,
                        detail=f"Duplicate question key: {question.key}",
                    )

                keys.add(question.key)

        return {
            "status": "Blueprint generated; no Google Form created yet",
            "event_name": request.event_name,
            "registration_type": registration_type,
            "max_participants": request.max_participants,
            "data_manager_ready": True,
            "rag": rag_info,
            "blueprint": blueprint.model_dump(),
        }

    except HTTPException:
        raise

    except Exception as exc:
        import traceback
        print("Gemini API error:", repr(exc), flush=True)
        traceback.print_exc()
        raise HTTPException(
            status_code=502,
            detail="Gemini request failed. Check the FastAPI terminal for details.",
        )


# =========================================
# 5. CONVERT BLUEPRINT QUESTIONS TO GOOGLE FORM ITEMS
# =========================================

def create_google_question(question: FormQuestion):
    question_type = question.type
    key = question.key.lower()

    if question_type in {
        "short_answer", "email", "phone", "number", "paragraph"
    }:
        return {
            "title": question.label,
            "questionItem": {
                "question": {
                    "required": question.required,
                    "textQuestion": {
                        "paragraph": question_type == "paragraph"
                    },
                }
            },
        }

    # Google Forms requires options for choice questions.
    # These are starter defaults; custom AI-generated options
    # will be added in a later improvement.
    if "year" in key:
        options = [
            "1st Year", "2nd Year", "3rd Year",
            "4th Year", "Other",
        ]
    elif "track" in key:
        options = [
            "AI/ML", "Web Development",
            "Cybersecurity", "Open Innovation",
        ]
    elif "team_size" in key:
        options = ["2", "3", "4"]
    elif "hear_about" in key or "referral" in key:
        options = [
            "College/Society", "Social Media", "Friend", "Other"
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
            "title": question.label,
            "questionItem": {
                "question": {
                    "required": question.required,
                    "choiceQuestion": {
                        "type": choice_types[question_type],
                        "options": [
                            {"value": option} for option in options
                        ],
                    },
                }
            },
        }

    raise ValueError(f"Unsupported question type: {question_type}")


# =========================================
# 6. CREATE ACTUAL GOOGLE FORM
# =========================================

@app.post("/create-google-form")
def create_google_form(request: CreateFormRequest):

    if not TOKEN_FILE.exists():
        raise HTTPException(
            status_code=500,
            detail="token.json missing. Run google_auth_test.py first.",
        )

    try:
        creds = Credentials.from_authorized_user_file(
            str(TOKEN_FILE)
        )

        if not creds.valid:
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                TOKEN_FILE.write_text(
                    creds.to_json(),
                    encoding="utf-8",
                )
            else:
                raise HTTPException(
                    status_code=401,
                    detail=(
                        "Google credentials expired. "
                        "Run google_auth_test.py to re-authorize."
                    ),
                )

        forms_service = build(
            "forms",
            "v1",
            credentials=creds,
        )

        blueprint = request.blueprint

        # Create an empty form
        form = forms_service.forms().create(
            body={
                "info": {
                    "title": blueprint.form_title,
                    "documentTitle": blueprint.form_title,
                }
            }
        ).execute()

        form_id = form["formId"]

        batch_requests = [
            {
                "updateFormInfo": {
                    "info": {
                        "description": blueprint.description,
                    },
                    "updateMask": "description",
                }
            }
        ]

        index = 0

        for section in blueprint.sections:
            # Add section heading
            batch_requests.append({
                "createItem": {
                    "item": {
                        "title": section.title,
                        "pageBreakItem": {},
                    },
                    "location": {"index": index},
                }
            })
            index += 1

            for question in section.questions:
                batch_requests.append({
                    "createItem": {
                        "item": create_google_question(question),
                        "location": {"index": index},
                    }
                })
                index += 1

        forms_service.forms().batchUpdate(
            formId=form_id,
            body={"requests": batch_requests},
        ).execute()

        # Create the matching Data Manager spreadsheet and save its workspace.
        # If this step fails, keep the already-created Google Form and report
        # the workspace issue separately instead of pretending the form failed.
        workspace = None
        workspace_error = None
        try:
            workspace = create_workspace_for_form(
                form_id=form_id,
                event_name=blueprint.form_title,
            )
        except Exception as exc:
            import traceback
            print("Workspace creation error:", repr(exc), flush=True)
            traceback.print_exc()
            workspace_error = (
                "Google Form was created, but its Data Manager workspace "
                "could not be created. Check the FastAPI terminal."
            )

        return {
            "status": "Google Form created successfully",
            "form_id": form_id,
            "edit_url": (
                f"https://docs.google.com/forms/d/{form_id}/edit"
            ),
            "responder_url": form.get(
                "responderUri",
                f"https://docs.google.com/forms/d/{form_id}/viewform",
            ),
            "message": "Review the form before sharing it.",
            "workspace": workspace,
            "workspace_error": workspace_error,
        }

    except HTTPException:
        raise

    except Exception as exc:
        import traceback

        print("Google Form creation error:", repr(exc), flush=True)
        traceback.print_exc()

        raise HTTPException(
            status_code=502,
            detail=(
                "Google Form creation failed. "
                "Check the FastAPI terminal for the actual error."
            ),
        )


# =========================================
# 7. UNIVERSAL DATA MANAGER
# =========================================

WORKSPACES_FILE = BASE_DIR / "workspaces.json"


class SyncResponsesRequest(BaseModel):
    form_id: str


class UpdateParticipantRequest(BaseModel):
    form_id: str
    participant_id: str
    full_name: str = ""
    email: str = ""
    phone: str = ""
    college: str = ""
    department: str = ""
    year: str = ""
    registration_status: str = "Registered"


def get_google_services():
    """Load Google credentials and prepare Forms + Sheets services."""
    if not TOKEN_FILE.exists():
        raise HTTPException(
            status_code=500,
            detail="token.json missing. Run google_auth_test.py first.",
        )

    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE))

    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        else:
            raise HTTPException(
                status_code=401,
                detail="Google authorization expired. Run google_auth_test.py again.",
            )

    return (
        build("forms", "v1", credentials=creds),
        build("sheets", "v4", credentials=creds),
    )


def load_workspaces():
    if not WORKSPACES_FILE.exists():
        return []

    with open(WORKSPACES_FILE, "r", encoding="utf-8") as file:
        return json.load(file)


@app.get("/workspaces")
def get_workspaces():
    """Return saved event workspaces for the frontend."""
    return [
        {
            "event_name": item.get("event_name", "Untitled Event"),
            "form_id": item.get("form_id", ""),
            "form_edit_url": item.get("form_edit_url", ""),
            "spreadsheet_id": item.get("spreadsheet_id", ""),
            "spreadsheet_url": item.get("spreadsheet_url", ""),
            "sync_enabled": item.get("sync_enabled", False),
        }
        for item in load_workspaces()
    ]


@app.get("/participants")
def get_participants(form_id: str):
    """Return participant rows for one saved event workspace."""
    workspace = next(
        (item for item in load_workspaces() if item.get("form_id") == form_id),
        None,
    )
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found for this Google Form.")
    spreadsheet_id = workspace.get("spreadsheet_id")
    if not spreadsheet_id:
        raise HTTPException(status_code=400, detail="This workspace has no linked spreadsheet.")
    try:
        _, sheets_service = get_google_services()
        result = sheets_service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range="Participants!A1:M",
        ).execute()
        rows = result.get("values", [])
        if not rows:
            return {"form_id": form_id, "headers": [], "participants": []}
        headers = rows[0]
        participants = []
        for row in rows[1:]:
            padded = row + [""] * (len(headers) - len(row))
            participants.append({headers[i]: padded[i] for i in range(len(headers))})
        return {"form_id": form_id, "headers": headers, "participants": participants}
    except HTTPException:
        raise
    except Exception as exc:
        print("Participants read error:", repr(exc), flush=True)
        raise HTTPException(status_code=500, detail="Could not load participants. Check the FastAPI terminal.")


@app.put("/participants")
def update_participant(request: UpdateParticipantRequest):
    """Update editable participant details directly in the linked Google Sheet."""
    workspace = next(
        (item for item in load_workspaces() if item.get("form_id") == request.form_id),
        None,
    )
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found for this Google Form.")
    spreadsheet_id = workspace.get("spreadsheet_id")
    if not spreadsheet_id:
        raise HTTPException(status_code=400, detail="This workspace has no linked spreadsheet.")
    if not request.participant_id.strip():
        raise HTTPException(status_code=400, detail="Participant ID is required.")

    try:
        _, sheets_service = get_google_services()
        result = sheets_service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range="Participants!A1:M",
        ).execute()
        rows = result.get("values", [])
        if not rows:
            raise HTTPException(status_code=404, detail="Participants sheet is empty.")
        headers = rows[0]
        if "Participant ID" not in headers:
            raise HTTPException(status_code=500, detail="Participant ID column is missing from the Participants sheet.")
        id_col = headers.index("Participant ID")
        sheet_row_number = None
        for index, row in enumerate(rows[1:], start=2):
            if len(row) > id_col and row[id_col] == request.participant_id:
                sheet_row_number = index
                break
        if sheet_row_number is None:
            raise HTTPException(status_code=404, detail="Participant not found. Refresh the participant list and try again.")

        updates = {
            "Full Name": request.full_name.strip(),
            "Email": request.email.strip(),
            "Phone": request.phone.strip(),
            "College": request.college.strip(),
            "Department": request.department.strip(),
            "Year": request.year.strip(),
            "Registration Status": request.registration_status.strip() or "Registered",
        }
        data = []
        for header, value in updates.items():
            if header in headers:
                column_letter = chr(ord("A") + headers.index(header))
                data.append({
                    "range": f"Participants!{column_letter}{sheet_row_number}",
                    "values": [[value]],
                })
        if not data:
            raise HTTPException(status_code=500, detail="No editable participant columns were found.")
        write_result = sheets_service.spreadsheets().values().batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={"valueInputOption": "RAW", "data": data},
        ).execute()

        # Read back the row so the API only reports success after verifying
        # that the linked Participants sheet contains the requested values.
        verify = sheets_service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range=f"Participants!A{sheet_row_number}:M{sheet_row_number}",
        ).execute()
        saved_row = verify.get("values", [[]])[0]
        saved_by_header = {
            headers[i]: saved_row[i] if i < len(saved_row) else ""
            for i in range(len(headers))
        }
        for header, expected in updates.items():
            if header in headers and str(saved_by_header.get(header, "")) != expected:
                raise HTTPException(
                    status_code=500,
                    detail=f"Google Sheets did not confirm the update for '{header}'.",
                )

        return {
            "success": True,
            "message": "Participant details saved and verified in Google Sheets.",
            "participant": saved_by_header,
            "updated_cells": write_result.get("totalUpdatedCells", 0),
        }
    except HTTPException:
        raise
    except Exception as exc:
        print("Participant update error:", repr(exc), flush=True)
        raise HTTPException(status_code=500, detail="Could not save participant changes. Check the FastAPI terminal.")


@app.post("/sync-responses")
def sync_responses(request: SyncResponsesRequest):
    """
    Sync Google Form answers into:
    1) Responses: one row per form submission, with unique headers for repeated member questions.
    2) Participants: one row per participant, refreshed on every sync without duplicates.
    """
    workspace = next(
        (item for item in load_workspaces() if item.get("form_id") == request.form_id),
        None,
    )
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found for this Google Form.")

    spreadsheet_id = workspace.get("spreadsheet_id")
    if not spreadsheet_id:
        raise HTTPException(status_code=400, detail="This workspace has no linked spreadsheet.")

    try:
        forms_service, sheets_service = get_google_services()
        form_data = forms_service.forms().get(formId=request.form_id).execute()

        # Build a question list in form order. Repeated titles become unique columns:
        # "Full Name", "Member 2 - Full Name", etc.
        question_list = []
        title_counts = {}
        question_map = {}
        for item in form_data.get("items", []):
            title = (item.get("title") or "").strip()
            question = item.get("questionItem", {}).get("question", {})
            question_id = question.get("questionId")
            if not question_id or not title:
                continue
            title_counts[title] = title_counts.get(title, 0) + 1
            occurrence = title_counts[title]
            unique_title = title if occurrence == 1 else f"Member {occurrence} - {title}"
            question_map[question_id] = {
                "title": title,
                "header": unique_title,
                "occurrence": occurrence,
            }
            question_list.append({
                "question_id": question_id,
                "title": title,
                "header": unique_title,
                "occurrence": occurrence,
            })

        print("Sync diagnostics: mapped question count =", len(question_map), flush=True)
        print("Sync diagnostics: unique question headers =", [q["header"] for q in question_list], flush=True)

        spreadsheet = sheets_service.spreadsheets().get(
            spreadsheetId=spreadsheet_id
        ).execute()
        sheet_titles = [
            sheet.get("properties", {}).get("title", "")
            for sheet in spreadsheet.get("sheets", [])
        ]
        missing_sheets = [
            {"addSheet": {"properties": {"title": name}}}
            for name in ("Responses", "Participants", "Sync Log")
            if name not in sheet_titles
        ]
        if missing_sheets:
            sheets_service.spreadsheets().batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"requests": missing_sheets},
            ).execute()

        # Fetch every response page from Google Forms.
        all_responses = []
        page_token = None
        while True:
            page_args = {"formId": request.form_id, "pageSize": 5000}
            if page_token:
                page_args["pageToken"] = page_token
            page = forms_service.forms().responses().list(**page_args).execute()
            all_responses.extend(page.get("responses", []))
            page_token = page.get("nextPageToken")
            if not page_token:
                break

        # Common/event-level fields are copied into every participant record.
        team_titles = {
            "Team Name", "Preferred Hackathon Track", "Total Number of Team Members",
            "Brief Concept / Problem Statement (Optional)", "Team GitHub / Project Portfolio URL",
        }

        def answer_text(answer_data):
            values = answer_data.get("textAnswers", {}).get("answers", [])
            return ", ".join(str(value.get("value", "")) for value in values).strip()

        def parse_participant_title(title, occurrence):
            """Map prefixed and legacy participant question labels to a member and field."""
            raw_title = (title or "").strip()
            member_number = occurrence or 1
            leader_match = re.match(r"^team\s*leader\s*[:\-]?\s*", raw_title, flags=re.IGNORECASE)
            member_match = re.match(r"^(?:team\s*)?member\s*(\d+)\s*[:\-]?\s*", raw_title, flags=re.IGNORECASE)
            if leader_match:
                member_number = 1
                raw_title = raw_title[leader_match.end():]
            elif member_match:
                member_number = int(member_match.group(1))
                raw_title = raw_title[member_match.end():]

            normalized = re.sub(r"[^a-z0-9]+", " ", raw_title.casefold()).strip()
            normalized = re.sub(r"\s+", " ", normalized)
            aliases = {
                "full name": "Full Name", "participant full name": "Full Name", "name": "Full Name",
                "email": "Email Address", "email address": "Email Address",
                "contact number": "Contact Number", "phone": "Contact Number",
                "phone number": "Contact Number", "mobile": "Contact Number", "mobile number": "Contact Number",
                "college": "College / University Name", "university": "College / University Name",
                "college name": "College / University Name", "university name": "College / University Name",
                "college university name": "College / University Name", "college university": "College / University Name",
                "department": "Department / Branch", "branch": "Department / Branch", "department branch": "Department / Branch",
                "year": "Year of Study", "year of study": "Year of Study", "study year": "Year of Study",
            }
            canonical_field = aliases.get(normalized)
            return (member_number, canonical_field) if canonical_field else (None, None)

        # Keep the most recent existing rows keyed by stable IDs, so sync is repeatable.
        existing_responses = sheets_service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id, range="Responses!A1:ZZ"
        ).execute().get("values", [])
        response_headers = ["Response ID", "Submitted At"] + [q["header"] for q in question_list]
        existing_response_rows = {}
        for row_index, row in enumerate(existing_responses[1:], start=2):
            if row and row[0]:
                existing_response_rows[str(row[0])] = row_index

        sheets_service.spreadsheets().values().update(
            spreadsheetId=spreadsheet_id,
            range="Responses!A1",
            valueInputOption="RAW",
            body={"values": [response_headers]},
        ).execute()

        response_rows_to_append = []
        response_rows_to_update = []
        participant_records = []

        for response in all_responses:
            response_id = str(response.get("responseId", "")).strip()
            if not response_id:
                continue

            answers = response.get("answers", {})
            answer_by_qid = {
                qid: answer_text(answer_data)
                for qid, answer_data in answers.items()
            }
            row_values = [response_id, response.get("lastSubmittedTime", "")] + [
                answer_by_qid.get(q["question_id"], "") for q in question_list
            ]

            if response_id in existing_response_rows:
                response_rows_to_update.append((existing_response_rows[response_id], row_values))
            else:
                response_rows_to_append.append(row_values)
                existing_response_rows[response_id] = -1

            common_values = {}
            for q in question_list:
                if q["title"] in team_titles and q["occurrence"] == 1:
                    common_values[q["title"]] = answer_by_qid.get(q["question_id"], "")

            # Supports labels like "Team Leader Full Name", "Team Member 2 Email Address",
            # and older forms that repeat the same title for each member.
            member_groups = {}
            for q in question_list:
                member_number, canonical_field = parse_participant_title(q["title"], q["occurrence"])
                if canonical_field:
                    member_groups.setdefault(member_number, {})[canonical_field] = answer_by_qid.get(
                        q["question_id"], ""
                    )

            for member_number, member in sorted(member_groups.items()):
                full_name = member.get("Full Name", "").strip()
                email = member.get("Email Address", "").strip()
                phone = member.get("Contact Number", "").strip()
                college = member.get("College / University Name", "").strip()
                department = member.get("Department / Branch", "").strip()
                year = member.get("Year of Study", "").strip()
                if not any([full_name, email, phone, college, department, year]):
                    continue

                participant_records.append({
                    "Participant ID": f"{response_id}-member-{member_number}",
                    "Event Name": workspace.get("event_name", ""),
                    "Registration ID": response_id,
                    "Team ID": response_id,
                    "Team Name": common_values.get("Team Name", ""),
                    "Role": "Team Leader" if member_number == 1 else f"Member {member_number}",
                    "Full Name": full_name,
                    "Email": email,
                    "Phone": phone,
                    "College": college,
                    "Department": department,
                    "Year": year,
                    "Registration Status": "Registered",
                })

        # Refresh existing raw response rows; append only IDs not already present.
        for row_number, row_values in response_rows_to_update:
            sheets_service.spreadsheets().values().update(
                spreadsheetId=spreadsheet_id,
                range=f"Responses!A{row_number}",
                valueInputOption="RAW",
                body={"values": [row_values]},
            ).execute()
        if response_rows_to_append:
            sheets_service.spreadsheets().values().append(
                spreadsheetId=spreadsheet_id,
                range="Responses!A1",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": response_rows_to_append},
            ).execute()

        # Participant rows are upserted by Participant ID, avoiding duplicates on repeat sync.
        participant_headers = [
            "Participant ID", "Event Name", "Registration ID", "Team ID", "Team Name",
            "Role", "Full Name", "Email", "Phone", "College", "Department", "Year",
            "Registration Status",
        ]
        existing_participants = sheets_service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id, range="Participants!A1:ZZ"
        ).execute().get("values", [])
        sheets_service.spreadsheets().values().update(
            spreadsheetId=spreadsheet_id,
            range="Participants!A1",
            valueInputOption="RAW",
            body={"values": [participant_headers]},
        ).execute()

        # Index existing participant rows by stable Participant ID. Keep their
        # current sheet values as the source of truth so manual organizer edits
        # (for example status, corrected email/phone) are not overwritten on sync.
        existing_participant_rows = {}
        existing_participant_values = {}
        for row_index, row in enumerate(existing_participants[1:], start=2):
            if row and row[0]:
                participant_id = str(row[0])
                existing_participant_rows[participant_id] = row_index
                padded_row = row + [""] * (len(participant_headers) - len(row))
                existing_participant_values[participant_id] = {
                    participant_headers[i]: padded_row[i]
                    for i in range(len(participant_headers))
                }

        participant_updates = []
        participant_appends = []
        seen_ids = set()
        for record in participant_records:
            participant_id = record["Participant ID"]
            if participant_id in seen_ids:
                continue
            seen_ids.add(participant_id)
            if participant_id in existing_participant_rows:
                # Preserve every non-empty value already in Participants.
                # Fill only blank cells from the latest Google Form response.
                existing_values = existing_participant_values[participant_id]
                merged = {}
                for header in participant_headers:
                    old_value = str(existing_values.get(header, "") or "").strip()
                    new_value = str(record.get(header, "") or "").strip()
                    merged[header] = old_value if old_value else new_value
                values = [merged.get(header, "") for header in participant_headers]
                participant_updates.append((existing_participant_rows[participant_id], values))
            else:
                values = [record.get(header, "") for header in participant_headers]
                participant_appends.append(values)
                existing_participant_rows[participant_id] = -1

        for row_number, values in participant_updates:
            sheets_service.spreadsheets().values().update(
                spreadsheetId=spreadsheet_id,
                range=f"Participants!A{row_number}",
                valueInputOption="RAW",
                body={"values": [values]},
            ).execute()
        if participant_appends:
            sheets_service.spreadsheets().values().append(
                spreadsheetId=spreadsheet_id,
                range="Participants!A1",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": participant_appends},
            ).execute()

        # Write a concise audit entry for this sync.
        sheets_service.spreadsheets().values().append(
            spreadsheetId=spreadsheet_id,
            range="Sync Log!A1",
            valueInputOption="RAW",
            insertDataOption="INSERT_ROWS",
            body={"values": [[
                __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
                workspace.get("event_name", ""),
                len(all_responses),
                "Success",
                f"Responses updated: {len(response_rows_to_update)}; new responses: {len(response_rows_to_append)}; participant records seen: {len(participant_records)}; new participant rows: {len(participant_appends)}",
            ]]},
        ).execute()

        return {
            "status": "success",
            "event_name": workspace.get("event_name", ""),
            "responses_found": len(all_responses),
            "new_responses_added": len(response_rows_to_append),
            "existing_responses_updated": len(response_rows_to_update),
            "participant_records_seen": len(participant_records),
            "new_participant_rows_added": len(participant_appends),
            "existing_participant_rows_updated": len(participant_updates),
            "mapped_questions": len(question_map),
            "spreadsheet_url": workspace.get("spreadsheet_url", ""),
            "message": (
                f"Sync complete. {len(participant_appends)} new participant rows added; "
                f"{len(participant_updates)} existing participant rows refreshed."
            ),
        }

    except HTTPException:
        raise
    except Exception as exc:
        import traceback
        print("Data Manager sync error:", repr(exc), flush=True)
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail="Sync failed. Check the FastAPI terminal for the actual error.",
        )


# =========================================
# 8. RAG INDEX & RETRIEVAL ROUTES
# =========================================

@app.get("/rag/status")
def rag_status():
    store = get_rag_store()
    if store is None:
        return {
            "ready": False,
            "index_dir": str(DEFAULT_INDEX_DIR),
            "pdf_dir": str(DEFAULT_PDF_DIR),
            "message": "RAG index has not been built yet. Run POST /rag/reindex or python -m rag.build_index.",
        }
    return store.stats()


@app.post("/rag/reindex")
def rag_reindex():
    if not client:
        raise HTTPException(
            status_code=500,
            detail="GEMINI_API_KEY missing. Check your .env file.",
        )
    try:
        store = build_rag_index(
            pdf_dir=DEFAULT_PDF_DIR,
            index_dir=DEFAULT_INDEX_DIR,
            client=client,
        )
        global _rag_store
        _rag_store = store
        return {
            "status": "success",
            **store.stats(),
        }
    except Exception as exc:
        import traceback
        print("RAG reindex error:", repr(exc), flush=True)
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to build RAG index: {exc}",
        )


@app.post("/rag/retrieve")
def rag_retrieve(request: RagRetrieveRequest):
    if not client:
        raise HTTPException(
            status_code=500,
            detail="GEMINI_API_KEY missing. Check your .env file.",
        )
    store = get_rag_store()
    if store is None:
        raise HTTPException(
            status_code=404,
            detail="RAG index has not been built yet. Run POST /rag/reindex or python -m rag.build_index.",
        )
    try:
        results = retrieve_relevant_chunks(
            query=request.query,
            top_k=request.top_k,
            min_score=request.min_score,
            store=store,
            client=client,
        )
        return {
            "query": request.query,
            "count": len(results),
            "results": results,
        }
    except Exception as exc:
        import traceback
        print("RAG retrieve error:", repr(exc), flush=True)
        traceback.print_exc()
        raise HTTPException(
            status_code=502,
            detail=f"RAG retrieval failed: {exc}",
        )

