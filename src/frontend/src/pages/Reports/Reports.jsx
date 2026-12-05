
import { useEffect, useState } from "react";
import {
  getReports,
  getReportCategories,
  deleteReport as deleteReportApi,
} from "../../services/api";
import "./Reports.css";

function normalizeReport(report) {
  return {
    ...report,
    status: report.status.charAt(0).toUpperCase() + report.status.slice(1),
    createdAt: report.created_at?.slice(0, 10) || "",
    updatedAt: report.updated_at?.slice(0, 10) || "",
  };
}

function Icon({ name, size = 17 }) {
  const paths = {
    search: <><circle cx="11" cy="11" r="8" /><path d="m21 21-4.35-4.35" /></>,
    file: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" /><path d="M14 2v6h6M8 13h8M8 17h8" /></>,
    download: <><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><path d="m7 10 5 5 5-5M12 15V3" /></>,
    trash: <><path d="M3 6h18M8 6V4h8v2m3 0-1 14H6L5 6" /><path d="M10 11v5M14 11v5" /></>,
    close: <path d="m18 6-12 12M6 6l12 12" />,
    bot: <><rect x="3" y="7" width="18" height="14" rx="3" /><path d="M12 3v4M8 13h.01M16 13h.01M9 17h6" /></>,
    send: <><path d="m22 2-7 20-4-9-9-4Z" /><path d="M22 2 11 13" /></>,
    eye: <><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" /><circle cx="12" cy="12" r="3" /></>,
  };

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {paths[name]}
    </svg>
  );
}

function ReportPreview({ report, onClose }) {
  if (!report) return null;

  return (
    <div className="report-modal-backdrop" onMouseDown={onClose}>
      <section
        className="report-preview-modal"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <header className="report-preview-header">
          <div>
            <span>REPORT PREVIEW</span>
            <h2>{report.title}</h2>
          </div>
          <button onClick={onClose} aria-label="Close preview">
            <Icon name="close" />
          </button>
        </header>

        <iframe title={report.title} srcDoc={report.html} />
      </section>
    </div>
  );
}

export default function Reports() {
  const [reports, setReports] = useState([]);
  const [activeTab, setActiveTab] = useState("REPORT");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("All categories");
  const [categories, setCategories] = useState(["All categories"]);
  const [status, setStatus] = useState("All statuses");
  const [selectedReport, setSelectedReport] = useState(null);
  const [chatPrompt, setChatPrompt] = useState("");
  const [chatNotice, setChatNotice] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");

  // Load available categories from backend.
  useEffect(() => {
    let active = true;

    async function loadCategories() {
      try {
        const result = await getReportCategories();

        if (!active) return;

        const availableCategories = result.items || [];

        setCategories(["All categories", ...availableCategories]);

        setCategory((current) =>
          current !== "All categories" &&
          !availableCategories.includes(current)
            ? "All categories"
            : current
        );
      } catch (error) {
        console.error("Could not load report categories:", error);
      }
    }

    loadCategories();

    return () => {
      active = false;
    };
  }, []);

  // Reload reports whenever filters change.
  useEffect(() => {
    let active = true;

    async function loadReports() {
      setIsLoading(true);
      setLoadError("");

      try {
        const result = await getReports({
          search,
          category,
          status: status === "All statuses" ? "" : status,
          type: activeTab,
        });

        if (active) {
          setReports((result.items || []).map(normalizeReport));
        }
      } catch (error) {
        if (active) {
          setLoadError(error.message);
        }
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    }

    loadReports();

    return () => {
      active = false;
    };
  }, [search, category, status, activeTab]);

  async function downloadReport(report) {
    const blob = new Blob([report.html], {
      type: "text/html;charset=utf-8",
    });

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = `${report.title.replace(/[^a-z0-9-_]/gi, "_")}.html`;
    link.click();

    URL.revokeObjectURL(url);
  }

  async function handleDeleteReport(reportId) {
    setActionError("");

    try {
      await deleteReportApi(reportId);

      setReports((current) =>
        current.filter((report) => report.id !== reportId)
      );

      if (selectedReport?.id === reportId) {
        setSelectedReport(null);
      }

      // Refresh categories in case the deleted artifact
      // was the only artifact belonging to its category.
      const result = await getReportCategories();
      const availableCategories = result.items || [];

      setCategories(["All categories", ...availableCategories]);

      setCategory((current) =>
        current !== "All categories" &&
        !availableCategories.includes(current)
          ? "All categories"
          : current
      );
    } catch (error) {
      setActionError(error.message);
    }
  }

  function handleChatSubmit(event) {
    event.preventDefault();

    if (!chatPrompt.trim()) return;

    setChatNotice(
      `Request prepared for Agent: "${chatPrompt.trim()}". Agent integration is not connected yet.`
    );

    setChatPrompt("");
  }

  return (
    <div className="reports-page">
      <header className="reports-header">
        <div>
          <h1>Reports</h1>
          <p>Manage, review and export your financial research reports</p>
        </div>
        <span className="reports-local-status">Backend connected</span>
      </header>

      <div className="reports-content">
        <section className="reports-main">
          <div className="reports-toolbar">
            <div className="reports-search">
              <Icon name="search" size={17} />
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder={`Search ${activeTab === "NOTE" ? "notes" : "reports"}...`}
              />
            </div>

            <select
              value={category}
              onChange={(event) => setCategory(event.target.value)}
            >
              {categories.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>

            <select
              value={status}
              onChange={(event) => setStatus(event.target.value)}
            >
              <option>All statuses</option>
              <option>Completed</option>
              <option>Draft</option>
            </select>
          </div>

          <div className="reports-tabs" role="tablist" aria-label="Content type">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "NOTE"}
              className={activeTab === "NOTE" ? "active" : ""}
              onClick={() => setActiveTab("NOTE")}
            >
              Notes
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "REPORT"}
              className={activeTab === "REPORT" ? "active" : ""}
              onClick={() => setActiveTab("REPORT")}
            >
              Reports
            </button>
          </div>

          <div className="reports-list-heading">
            <div>
              <h2>{activeTab === "NOTE" ? "Your notes" : "Your reports"}</h2>
              <p>
                {reports.length} {activeTab === "NOTE" ? "notes" : "reports"} found
              </p>
            </div>
          </div>

          {actionError && <p role="alert">{actionError}</p>}

          <div className="reports-list">
            {isLoading ? (
              <div className="reports-empty">
                <strong>Loading reports...</strong>
              </div>
            ) : loadError ? (
              <div className="reports-empty">
                <strong>Could not load reports</strong>
                <p>{loadError}</p>
              </div>
            ) : reports.length === 0 ? (
              <div className="reports-empty">
                <Icon name="file" size={27} />
                <strong>
                  No {activeTab === "NOTE" ? "notes" : "reports"} found
                </strong>
                <p>Try changing your search or filters.</p>
              </div>
            ) : (
              reports.map((report) => (
                <article className="report-card" key={report.id}>
                  <div className="report-card-icon">
                    <Icon name="file" size={20} />
                  </div>

                  <div className="report-card-info">
                    <div className="report-title-row">
                      <h3>{report.title}</h3>
                      <span
                        className={`report-status ${report.status.toLowerCase()}`}
                      >
                        {report.status}
                      </span>
                    </div>

                    <p>{report.summary}</p>

                    <div className="report-metadata">
                      <span>{report.id}</span>
                      <span>{report.category}</span>
                      <span>{report.updatedAt}</span>
                    </div>
                  </div>

                  <div className="report-actions">
                    <button
                      title="Preview"
                      onClick={() => setSelectedReport(report)}
                    >
                      <Icon name="eye" />
                    </button>

                    <button
                      title="Download HTML"
                      onClick={() => downloadReport(report)}
                    >
                      <Icon name="download" />
                    </button>

                    <button
                      title="Delete"
                      onClick={() => handleDeleteReport(report.id)}
                    >
                      <Icon name="trash" />
                    </button>
                  </div>
                </article>
              ))
            )}
          </div>
        </section>

        <aside className="reports-agent-panel">
          <div className="reports-agent-heading">
            <div className="reports-agent-icon">
              <Icon name="bot" size={19} />
            </div>
            <div>
              <h2>Report Assistant</h2>
              <p>Manage reports with natural language</p>
            </div>
          </div>

          <div className="reports-agent-body">
            <div className="reports-agent-welcome">
              <strong>What would you like to do?</strong>
              <p>Ask the Agent to update, explain or manage your reports.</p>
            </div>

            {[
              "Summarize my latest report",
              "Update the selected report",
              "Find reports about gold",
            ].map((suggestion) => (
              <button
                className="report-chat-suggestion"
                key={suggestion}
                onClick={() => setChatPrompt(suggestion)}
              >
                {suggestion}
              </button>
            ))}

            {chatNotice && (
              <div className="report-chat-notice">{chatNotice}</div>
            )}
          </div>

          <form
            className="report-chat-composer"
            onSubmit={handleChatSubmit}
          >
            <textarea
              value={chatPrompt}
              onChange={(event) => setChatPrompt(event.target.value)}
              placeholder="Ask about your reports..."
              rows={3}
            />

            <div>
              <span>Agent integration pending</span>
              <button
                type="submit"
                disabled={!chatPrompt.trim()}
                aria-label="Send request"
              >
                <Icon name="send" size={16} />
              </button>
            </div>
          </form>
        </aside>
      </div>

      <ReportPreview
        report={selectedReport}
        onClose={() => setSelectedReport(null)}
      />
    </div>
  );
}
