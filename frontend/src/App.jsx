
import { useCallback, useEffect, useState } from "react";
import "./App.css";

const API_BASE_URL = "http://127.0.0.1:8000";

function App() {
  const [activePage, setActivePage] = useState("create");

  const [eventName, setEventName] = useState("");
  const [eventType, setEventType] = useState("Hackathon");
  const [deadline, setDeadline] = useState("");
  const [teamSizeMin, setTeamSizeMin] = useState(2);
  const [teamSizeMax, setTeamSizeMax] = useState(4);

  const [loading, setLoading] = useState(false);
  const [creatingForm, setCreatingForm] = useState(false);
  const [errorMessage, setErrorMessage] = useState("");
  const [createError, setCreateError] = useState("");
  const [blueprint, setBlueprint] = useState(null);
  const [createdForm, setCreatedForm] = useState(null);

  const [workspaces, setWorkspaces] = useState([]);
  const [loadingWorkspaces, setLoadingWorkspaces] = useState(false);
  const [workspaceError, setWorkspaceError] = useState("");
  const [syncingFormId, setSyncingFormId] = useState("");
  const [syncMessages, setSyncMessages] = useState({});
  const [selectedFormId, setSelectedFormId] = useState("");
  const [participants, setParticipants] = useState([]);
  const [participantLoading, setParticipantLoading] = useState(false);
  const [participantError, setParticipantError] = useState("");
  const [participantSearch, setParticipantSearch] = useState("");
  const [departmentFilter, setDepartmentFilter] = useState("All");
  const [yearFilter, setYearFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");
  const [editingParticipant, setEditingParticipant] = useState(null);
  const [participantEditForm, setParticipantEditForm] = useState({});
  const [savingParticipant, setSavingParticipant] = useState(false);
  const [participantSaveMessage, setParticipantSaveMessage] = useState("");
  const [participantSaveError, setParticipantSaveError] = useState("");

  const loadWorkspaces = useCallback(async () => {
    setLoadingWorkspaces(true);
    setWorkspaceError("");

    try {
      const response = await fetch(`${API_BASE_URL}/workspaces`);
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Could not load forms.");
      }

      setWorkspaces(Array.isArray(data) ? data : []);
    } catch (error) {
      setWorkspaceError(
        error.message === "Failed to fetch"
          ? "Backend connection failed. Check FastAPI."
          : error.message
      );
    } finally {
      setLoadingWorkspaces(false);
    }
  }, []);

  useEffect(() => {
    loadWorkspaces();
  }, [loadWorkspaces]);

  async function handleSubmit(event) {
    event.preventDefault();

    setLoading(true);
    setErrorMessage("");
    setCreateError("");
    setBlueprint(null);
    setCreatedForm(null);

    try {
      const response = await fetch(`${API_BASE_URL}/generate-form`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          event_name: eventName.trim(),
          event_type: eventType,
          max_participants: 100,
          deadline,
          collect_team_details: true,
          team_size_min: Number(teamSizeMin),
          team_size_max: Number(teamSizeMax),
        }),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Form generation failed.");
      }

      setBlueprint(data.blueprint);
    } catch (error) {
      setErrorMessage(
        error.message === "Failed to fetch"
          ? "Backend se connection nahi ho paaya. FastAPI check karo."
          : error.message
      );
    } finally {
      setLoading(false);
    }
  }

  async function handleCreateGoogleForm() {
    if (!blueprint || creatingForm) return;

    if (
      !window.confirm(
        "Kya tum is blueprint se actual Google Form create karna chahte ho?"
      )
    ) {
      return;
    }

    setCreatingForm(true);
    setCreateError("");
    setCreatedForm(null);

    try {
      const response = await fetch(
        `${API_BASE_URL}/create-google-form`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ blueprint }),
        }
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Google Form creation failed.");
      }

      setCreatedForm(data);
      await loadWorkspaces();
    } catch (error) {
      setCreateError(
        error.message === "Failed to fetch"
          ? "Backend connection failed. Check FastAPI."
          : error.message
      );
    } finally {
      setCreatingForm(false);
    }
  }

  async function handleSync(formId) {
    setSyncingFormId(formId);
    setSyncMessages((previous) => ({
      ...previous,
      [formId]: null,
    }));

    try {
      const response = await fetch(`${API_BASE_URL}/sync-responses`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ form_id: formId }),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Sync failed.");
      }

      setSyncMessages((previous) => ({
        ...previous,
        [formId]: {
          success: true,
          text: `${data.message} New responses added: ${data.new_responses_added}.`,
        },
      }));
    } catch (error) {
      setSyncMessages((previous) => ({
        ...previous,
        [formId]: {
          success: false,
          text: error.message,
        },
      }));
    } finally {
      setSyncingFormId("");
    }
  }

  useEffect(() => {
    if (!selectedFormId && workspaces.length > 0) {
      setSelectedFormId(workspaces[0].form_id);
    }
  }, [workspaces, selectedFormId]);

  const loadParticipants = useCallback(async (formId) => {
    if (!formId) {
      setParticipants([]);
      return;
    }
    setParticipantLoading(true);
    setParticipantError("");
    try {
      const response = await fetch(`${API_BASE_URL}/participants?form_id=${encodeURIComponent(formId)}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not load participants.");
      setParticipants(Array.isArray(data.participants) ? data.participants : []);
    } catch (error) {
      setParticipantError(error.message === "Failed to fetch" ? "Backend connection failed. Check FastAPI." : error.message);
      setParticipants([]);
    } finally {
      setParticipantLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activePage === "data" && selectedFormId) loadParticipants(selectedFormId);
  }, [activePage, selectedFormId, loadParticipants]);

  const uniqueFilterValues = (key) => [...new Set(participants.map((row) => (row[key] || "").trim()).filter(Boolean))].sort();
  const filteredParticipants = participants.filter((row) => {
    const query = participantSearch.trim().toLowerCase();
    const matchesSearch = !query || [row["Full Name"], row.Email, row.Phone].some((value) => String(value || "").toLowerCase().includes(query));
    return matchesSearch
      && (departmentFilter === "All" || row.Department === departmentFilter)
      && (yearFilter === "All" || row.Year === yearFilter)
      && (statusFilter === "All" || row["Registration Status"] === statusFilter);
  });

  function startEditingParticipant(row) {
    setEditingParticipant(row);
    setParticipantEditForm({
      full_name: row["Full Name"] || "",
      email: row.Email || "",
      phone: row.Phone || "",
      college: row.College || "",
      department: row.Department || "",
      year: row.Year || "",
      registration_status: row["Registration Status"] || "Registered",
    });
    setParticipantSaveMessage("");
    setParticipantSaveError("");
  }

  async function saveParticipantChanges(event) {
    event.preventDefault();
    if (!editingParticipant || !selectedFormId) return;
    setSavingParticipant(true);
    setParticipantSaveMessage("");
    setParticipantSaveError("");
    try {
      const response = await fetch(`${API_BASE_URL}/participants`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          form_id: selectedFormId,
          participant_id: editingParticipant["Participant ID"],
          ...participantEditForm,
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not save participant.");
      // Reload from the backend after saving instead of trusting local state.
      // This ensures the table and CSV reflect what is actually stored in Sheets.
      await loadParticipants(selectedFormId);
      setParticipantSaveMessage(data.message || "Participant changes saved and verified.");
      setEditingParticipant(null);
    } catch (error) {
      setParticipantSaveError(error.message === "Failed to fetch" ? "Backend connection failed. Check FastAPI." : error.message);
    } finally {
      setSavingParticipant(false);
    }
  }

  function exportParticipantsCsv() {
    if (filteredParticipants.length === 0) return;
    const headers = ["Participant ID", "Event Name", "Registration ID", "Team ID", "Team Name", "Role", "Full Name", "Email", "Phone", "College", "Department", "Year", "Registration Status"];
    const escapeCsv = (value) => `"${String(value ?? "").replace(/"/g, '""')}"`;
    const csv = [headers, ...filteredParticipants.map((row) => headers.map((header) => row[header] || ""))]
      .map((row) => row.map(escapeCsv).join(",")).join("\r\n");
    const blob = new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "Agent-participants.csv";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  const totalForms = workspaces.length;
  const totalSheets = workspaces.filter(
    (workspace) => workspace.spreadsheet_url
  ).length;

  function renderWorkspaceCard(workspace) {
    return (
      <article className="workspace-card" key={workspace.form_id}>
        <div className="workspace-card-heading">
          <div className="workspace-icon">📋</div>
          <div className="workspace-title">
            <h3>{workspace.event_name}</h3>
            <p>Google Form workspace</p>
          </div>
          <span className="status-badge">Created</span>
        </div>

        <div className="workspace-links">
          {workspace.form_edit_url && (
            <a
              href={workspace.form_edit_url}
              target="_blank"
              rel="noreferrer"
              className="secondary-button"
            >
              Open Form ↗
            </a>
          )}

          {workspace.spreadsheet_url && (
            <a
              href={workspace.spreadsheet_url}
              target="_blank"
              rel="noreferrer"
              className="secondary-button"
            >
              Open Data Sheet ↗
            </a>
          )}
        </div>

        {activePage === "data" && (
          <div className="sync-area">
            <button
              type="button"
              onClick={() => handleSync(workspace.form_id)}
              disabled={syncingFormId === workspace.form_id}
            >
              {syncingFormId === workspace.form_id
                ? "Syncing..."
                : "↻ Sync Responses"}
            </button>

            {syncMessages[workspace.form_id] && (
              <p
                className={
                  syncMessages[workspace.form_id].success
                    ? "success-message"
                    : "error-message"
                }
                role="status"
              >
                {syncMessages[workspace.form_id].text}
              </p>
            )}
          </div>
        )}
      </article>
    );
  }

  function renderWorkspaceList() {
    if (loadingWorkspaces) {
      return <p>Loading your forms...</p>;
    }

    if (workspaceError) {
      return (
        <p className="error-message" role="alert">
          {workspaceError}
        </p>
      );
    }

    if (workspaces.length === 0) {
      return (
        <div className="empty-state">
          <h3>No saved forms yet</h3>
          <p>
            Create a form and connect its workspace to see it here.
          </p>
          <button type="button" onClick={() => setActivePage("create")}>
            Create Event
          </button>
        </div>
      );
    }

    return (
      <div className="workspace-list">
        {workspaces.map(renderWorkspaceCard)}
      </div>
    );
  }

  return (
    <div className="app">
      <aside className="sidebar">
        <h2>⚡ AgentCore AI</h2>
        <p className="sidebar-caption">FORM AUTOMATION</p>

        <button
          className={activePage === "create" ? "nav-item active" : "nav-item"}
          onClick={() => setActivePage("create")}
        >
          ✨ Create Event
        </button>

        <button
          className={activePage === "forms" ? "nav-item active" : "nav-item"}
          onClick={() => setActivePage("forms")}
        >
          📋 My Forms
        </button>

        <button
          className={activePage === "data" ? "nav-item active" : "nav-item"}
          onClick={() => setActivePage("data")}
        >
          📊 Data Manager
        </button>
      </aside>

      <main className="main-content">
        {activePage === "create" && (
          <>
            <header>
              <p className="eyebrow">AgentCore · FORM AUTOMATION</p>
              <h1>Create your event form</h1>
              <p className="subtitle">
                Describe your event and generate a registration form with AI.
              </p>
            </header>

            <section className="form-card">
              <h2>Event Details</h2>
              <p className="card-description">
                Enter the basic information to get started.
              </p>

              <form onSubmit={handleSubmit}>
                <label htmlFor="eventName">Event name</label>
                <input
                  id="eventName"
                  value={eventName}
                  onChange={(e) => setEventName(e.target.value)}
                  placeholder="e.g. AgentCore Hackathon 2026"
                  required
                />

                <label htmlFor="eventType">Event type</label>
                <select
                  id="eventType"
                  value={eventType}
                  onChange={(e) => setEventType(e.target.value)}
                >
                  <option>Hackathon</option>
                  <option>Ideathon</option>
                  <option>Workshop</option>
                  <option>Competition</option>
                  <option>Seminar</option>
                </select>

                <label htmlFor="deadline">Registration deadline</label>
                <input
                  id="deadline"
                  type="date"
                  value={deadline}
                  onChange={(e) => setDeadline(e.target.value)}
                  required
                />

                <div className="team-size">
                  <div>
                    <label htmlFor="minSize">Minimum team size</label>
                    <input
                      id="minSize"
                      type="number"
                      min="1"
                      max={teamSizeMax}
                      value={teamSizeMin}
                      onChange={(e) =>
                        setTeamSizeMin(Number(e.target.value))
                      }
                      required
                    />
                  </div>

                  <div>
                    <label htmlFor="maxSize">Maximum team size</label>
                    <input
                      id="maxSize"
                      type="number"
                      min={teamSizeMin}
                      value={teamSizeMax}
                      onChange={(e) =>
                        setTeamSizeMax(Number(e.target.value))
                      }
                      required
                    />
                  </div>
                </div>

                <button type="submit" disabled={loading}>
                  {loading ? "Generating form..." : "✨ Generate with AI"}
                </button>
              </form>

              {errorMessage && (
                <p className="error-message" role="alert">
                  {errorMessage}
                </p>
              )}
            </section>

            {blueprint && (
              <section className="form-card blueprint-card">
                <p className="eyebrow">AI GENERATED BLUEPRINT</p>
                <h2>{blueprint.form_title}</h2>
                <p className="card-description">{blueprint.description}</p>

                <p>
                  <strong>Registration type:</strong>{" "}
                  {blueprint.registration_type}
                </p>

                {blueprint.registration_type === "team" && (
                  <p>
                    <strong>Team size:</strong> {blueprint.team_size_min}–
                    {blueprint.team_size_max}
                  </p>
                )}

                {blueprint.sections?.map((section, index) => (
                  <div key={`${section.title}-${index}`}>
                    <h3>{section.title}</h3>
                    <ul>
                      {section.questions.map((question) => (
                        <li key={question.key}>
                          {question.label}
                          {question.required ? " *" : ""}
                          <span className="question-type">
                            {" "}({question.type.replaceAll("_", " ")})
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}

                <p className="card-description">
                  Review the questions before creating the Google Form.
                </p>

                <button
                  type="button"
                  onClick={handleCreateGoogleForm}
                  disabled={creatingForm}
                >
                  {creatingForm ? "Creating Google Form..." : "📝 Create Google Form"}
                </button>

                {createError && (
                  <p className="error-message" role="alert">
                    {createError}
                  </p>
                )}

                {createdForm && (
                  <div className="created-form-links">
                    <h3>Google Form created successfully!</h3>
                    <p>
                      <a href={createdForm.edit_url} target="_blank" rel="noreferrer">
                        Open Form Editor ↗
                      </a>
                    </p>
                    <p>
                      <a
                        href={createdForm.responder_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Open Registration Form ↗
                      </a>
                    </p>
                    <p className="card-description">{createdForm.message}</p>
                    <p className="card-description">
                      Workspace list refresh ho gayi hai. Agar form list mein
                      nahi dikhta, backend mein automatic workspace creation
                      abhi connect karna baaki hai.
                    </p>
                  </div>
                )}
              </section>
            )}
          </>
        )}

        {activePage === "forms" && (
          <>
            <header>
              <p className="eyebrow">YOUR EVENT WORKSPACES</p>
              <h1>My Forms</h1>
              <p className="subtitle">
                View your saved Google Forms and open their editors.
              </p>
            </header>

            <section className="stats-grid">
              <div className="stat-card">
                <span>Google Forms</span>
                <strong>{totalForms}</strong>
              </div>
              <div className="stat-card">
                <span>Linked Data Sheets</span>
                <strong>{totalSheets}</strong>
              </div>
            </section>

            <section className="form-card">
              <div className="section-toolbar">
                <h2>All Forms</h2>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={loadWorkspaces}
                  disabled={loadingWorkspaces}
                >
                  ↻ Refresh
                </button>
              </div>
              {renderWorkspaceList()}
            </section>
          </>
        )}

        {activePage === "data" && (
          <>
            <header>
              <p className="eyebrow">REGISTRATION DATA</p>
              <h1>Data Manager</h1>
              <p className="subtitle">
                Open event spreadsheets and sync new form responses.
              </p>
            </header>

            <section className="stats-grid">
              <div className="stat-card">
                <span>Workspaces</span>
                <strong>{totalForms}</strong>
              </div>
              <div className="stat-card">
                <span>Linked Sheets</span>
                <strong>{totalSheets}</strong>
              </div>
            </section>

            <section className="form-card">
              <div className="section-toolbar">
                <h2>Participants</h2>
                <button type="button" className="secondary-button" onClick={() => loadParticipants(selectedFormId)} disabled={participantLoading || !selectedFormId}>
                  {participantLoading ? "Loading..." : "↻ Refresh Participants"}
                </button>
              </div>
              <label htmlFor="participant-form">Event workspace</label>
              <select id="participant-form" value={selectedFormId} onChange={(e) => setSelectedFormId(e.target.value)}>
                <option value="">Select an event</option>
                {workspaces.map((workspace) => <option key={workspace.form_id} value={workspace.form_id}>{workspace.event_name}</option>)}
              </select>
              {participantError && <p className="error-message" role="alert">{participantError}</p>}
              <div className="participant-filters">
                <label>Search name, email or phone
                  <input value={participantSearch} onChange={(e) => setParticipantSearch(e.target.value)} placeholder="Search participants..." />
                </label>
                <label>Department
                  <select value={departmentFilter} onChange={(e) => setDepartmentFilter(e.target.value)}>
                    <option value="All">All departments</option>
                    {uniqueFilterValues("Department").map((value) => <option key={value} value={value}>{value}</option>)}
                  </select>
                </label>
                <label>Year
                  <select value={yearFilter} onChange={(e) => setYearFilter(e.target.value)}>
                    <option value="All">All years</option>
                    {uniqueFilterValues("Year").map((value) => <option key={value} value={value}>{value}</option>)}
                  </select>
                </label>
                <label>Status
                  <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                    <option value="All">All statuses</option>
                    {uniqueFilterValues("Registration Status").map((value) => <option key={value} value={value}>{value}</option>)}
                  </select>
                </label>
              </div>
              <div className="section-toolbar">
                <p>{filteredParticipants.length} matching participants · {participants.length} total</p>
                <button type="button" onClick={exportParticipantsCsv} disabled={filteredParticipants.length === 0}>⬇ Export CSV</button>
              </div>
              {participantSaveMessage && <p className="success-message" role="status">{participantSaveMessage}</p>}
              {participantSaveError && <p className="error-message" role="alert">{participantSaveError}</p>}
              {editingParticipant && (
                <form onSubmit={saveParticipantChanges} className="form-card" style={{ margin: "16px 0", padding: "20px", background: "#f8fafc" }}>
                  <div className="section-toolbar">
                    <h3>Edit participant</h3>
                    <button type="button" className="secondary-button" onClick={() => setEditingParticipant(null)} disabled={savingParticipant}>Cancel</button>
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "12px" }}>
                    {[ ["full_name", "Full name"], ["email", "Email"], ["phone", "Phone"], ["college", "College"], ["department", "Department"], ["year", "Year"] ].map(([key, label]) => (
                      <label key={key}>{label}
                        <input value={participantEditForm[key] || ""} onChange={(e) => setParticipantEditForm((old) => ({ ...old, [key]: e.target.value }))} />
                      </label>
                    ))}
                    <label>Registration status
                      <select value={participantEditForm.registration_status || "Registered"} onChange={(e) => setParticipantEditForm((old) => ({ ...old, registration_status: e.target.value }))}>
                        <option>Registered</option><option>Pending</option><option>Confirmed</option><option>Waitlisted</option><option>Cancelled</option>
                      </select>
                    </label>
                  </div>
                  <button type="submit" disabled={savingParticipant} style={{ marginTop: "14px" }}>{savingParticipant ? "Saving to Google Sheets..." : "Save changes"}</button>
                </form>
              )}
              {participantLoading ? <p>Loading participants...</p> : (
                <div
                  className="participant-table-wrap"
                  style={{
                    width: "100%",
                    maxWidth: "100%",
                    overflowX: "auto",
                    border: "1px solid #e2e8f0",
                    borderRadius: "12px",
                    marginTop: "12px",
                  }}
                >
                  <table
                    className="participant-table"
                    style={{
                      width: "100%",
                      minWidth: "900px",
                      borderCollapse: "separate",
                      borderSpacing: 0,
                      tableLayout: "auto",
                      fontSize: "14px",
                      textAlign: "left",
                    }}
                  >
                    <thead>
                      <tr>
                        {["Name", "Email", "Phone", "Team", "Department", "Year", "Status", "Action"].map((heading) => (
                          <th
                            key={heading}
                            style={{
                              padding: "14px 16px",
                              background: "#f8fafc",
                              color: "#334155",
                              fontWeight: 700,
                              whiteSpace: "nowrap",
                              borderBottom: "1px solid #e2e8f0",
                            }}
                          >
                            {heading}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {filteredParticipants.map((row) => (
                        <tr key={row["Participant ID"] || row.Email || row["Full Name"]}>
                          {[row["Full Name"], row.Email, row.Phone, row["Team Name"], row.Department, row.Year, row["Registration Status"]].map((value, index) => (
                            <td
                              key={`${row["Participant ID"] || row.Email || row["Full Name"]}-${index}`}
                              style={{
                                padding: "14px 16px",
                                color: "#0f172a",
                                verticalAlign: "top",
                                whiteSpace: index === 0 || index === 3 || index === 4 ? "normal" : "nowrap",
                                minWidth: index === 0 ? "150px" : index === 1 ? "220px" : index === 2 ? "140px" : "110px",
                                maxWidth: index === 0 || index === 3 || index === 4 ? "220px" : undefined,
                                overflowWrap: "anywhere",
                                borderBottom: "1px solid #f1f5f9",
                              }}
                            >
                              {value || "—"}
                            </td>
                          ))}
                          <td style={{ padding: "14px 16px", borderBottom: "1px solid #f1f5f9", whiteSpace: "nowrap" }}>
                            <button type="button" className="secondary-button" onClick={() => startEditingParticipant(row)}>Edit</button>
                          </td>
                        </tr>
                      ))}
                      {filteredParticipants.length === 0 && (
                        <tr>
                          <td colSpan="8" style={{ padding: "24px", textAlign: "center", color: "#64748b" }}>
                            No matching participants found.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <section className="form-card">
              <div className="section-toolbar">
                <h2>Event Data Sheets</h2>
                <button
                  type="button"
                  className="secondary-button"
                  onClick={loadWorkspaces}
                  disabled={loadingWorkspaces}
                >
                  ↻ Refresh
                </button>
              </div>
              {renderWorkspaceList()}
            </section>
          </>
        )}

        <p className="footer-note">
          Powered by Gemini AI · FastAPI · Google Forms · Google Sheets · Akhil Sharma
        </p>
      </main>
    </div>
  );
}

export default App;
