# AgentCore 🤖

**An AI-powered platform for intelligent form generation, automation, and data management.**

AgentCore simplifies event registration by combining Generative AI, intelligent workflows, and Google integrations to create customized forms and streamline response management.

## 🚀 Key Features

- **AI-Powered Form Generation:** Generate customized registration forms from natural-language event requirements.
- **Intelligent Form Design:** Use relevant previous form examples and reusable question patterns through Retrieval-Augmented Generation (RAG).
- **Google Forms Automation:** Create and manage forms using Google Forms API integration.
- **Automated Data Management:** Organize registration responses and support response-sheet workflows.
- **Flexible Registration Workflows:** Configure event details, deadlines, participant limits, and team-based registration.
- **Interactive Web Interface:** Manage the form-generation workflow through a React frontend.

## 🧠 Technology Stack

- **Frontend:** React, Vite
- **Backend:** Python, FastAPI
- **Generative AI:** Google Gemini API
- **Retrieval:** RAG-based retrieval of relevant form examples
- **Integrations:** Google Forms API, Google Sheets API

## ⚙️ How It Works

1. Provide event requirements through the frontend.
2. Process the request using the FastAPI backend.
3. Use Gemini and relevant retrieved examples to generate a form blueprint.
4. Create the customized Google Form through API integration.
5. Organize and manage registration responses.

## 📂 Project Structure

```text
AgentCore/
├── frontend/                 # React + Vite interface
├── main.py                   # FastAPI application
├── create_from_ai.py         # AI-assisted form creation
├── create_manager_sheet.py   # Response management sheet
├── sync_responses.py         # Response synchronization
├── workspace_manager.py      # Workspace management
├── .gitignore
└── README.md
```

## 🔐 Security

- Keep API keys and OAuth credentials private.
- Never commit `.env` files, Google tokens, or credential files.
- Configure secrets securely before deployment.

## 📌 Project Status

AgentCore is under active development. Features and integrations are being refined as the platform evolves.

## 🎯 Vision

To make form creation and event data management faster, smarter, and more adaptable through AI-powered automation.