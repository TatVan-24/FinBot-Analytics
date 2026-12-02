
import { useRef, useState } from "react";
import "./Anomaly.css";

function Icon({ name, size = 18 }) {
  const paths = {
    bot: <><rect x="3" y="7" width="18" height="14" rx="3" /><path d="M12 3v4M8 13h.01M16 13h.01M9 17h6" /></>,
    upload: <><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><path d="m17 8-5-5-5 5M12 3v12" /></>,
    file: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" /><path d="M14 2v6h6M8 13h8M8 17h8" /></>,
    send: <><path d="m22 2-7 20-4-9-9-4Z" /><path d="M22 2 11 13" /></>,
    check: <path d="m5 12 4 4L19 6" />,
    alert: <><path d="M10.3 3.9 2.5 17.4A2 2 0 0 0 4.2 20h15.6a2 2 0 0 0 1.7-2.6L13.7 3.9a2 2 0 0 0-3.4 0Z" /><path d="M12 9v4M12 17h.01" /></>,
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

// Parse CSV có hỗ trợ dấu phẩy bên trong quoted fields.
function parseCSV(text) {
  const rows = [];
  let row = [];
  let cell = "";
  let inQuotes = false;

  for (let i = 0; i < text.length; i += 1) {
    const char = text[i];
    const next = text[i + 1];

    if (char === '"' && inQuotes && next === '"') {
      cell += '"';
      i += 1;
    } else if (char === '"') {
      inQuotes = !inQuotes;
    } else if (char === "," && !inQuotes) {
      row.push(cell.trim());
      cell = "";
    } else if ((char === "\n" || char === "\r") && !inQuotes) {
      if (char === "\r" && next === "\n") i += 1;
      row.push(cell.trim());

      if (row.some((value) => value !== "")) rows.push(row);

      row = [];
      cell = "";
    } else {
      cell += char;
    }
  }

  row.push(cell.trim());
  if (row.some((value) => value !== "")) rows.push(row);

  if (rows.length < 2) {
    throw new Error("CSV cần có header và ít nhất một dòng dữ liệu.");
  }

  const headers = rows[0];
  const data = rows.slice(1).map((values) =>
    Object.fromEntries(
      headers.map((header, index) => [header || `Column ${index + 1}`, values[index] ?? ""])
    )
  );

  return { headers, data };
}

function DatasetPreview({ dataset, onRemove }) {
  const previewRows = dataset.data.slice(0, 5);

  return (
    <section className="anomaly-dataset-card">
      <div className="dataset-card-header">
        <div className="dataset-file-icon">
          <Icon name="file" size={18} />
        </div>

        <div className="dataset-file-info">
          <strong>{dataset.name}</strong>
          <span>
            {dataset.data.length.toLocaleString()} rows · {dataset.headers.length} columns
          </span>
        </div>

        <button className="dataset-remove" onClick={onRemove} title="Remove file">
          ×
        </button>
      </div>

      <div className="dataset-table-wrap">
        <table className="dataset-table">
          <thead>
            <tr>
              {dataset.headers.map((header) => (
                <th key={header}>{header}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {previewRows.map((row, index) => (
              <tr key={index}>
                {dataset.headers.map((header) => (
                  <td key={header}>{row[header]}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="dataset-preview-footer">
        Previewing first {previewRows.length} of {dataset.data.length} rows
      </div>
    </section>
  );
}

export default function Anomaly() {
  const [messages, setMessages] = useState([]);
  const [prompt, setPrompt] = useState("");
  const [dataset, setDataset] = useState(null);
  const [pendingConfirmation, setPendingConfirmation] = useState(false);
  const [notice, setNotice] = useState("");
  const [fileError, setFileError] = useState("");
  const fileInputRef = useRef(null);

  async function handleFileChange(event) {
    const file = event.target.files?.[0];
    if (!file) return;

    setFileError("");
    setNotice("");
    setPendingConfirmation(false);

    if (!file.name.toLowerCase().endsWith(".csv")) {
      setFileError("Please select a CSV file.");
      event.target.value = "";
      return;
    }

    try {
      const content = await file.text();
      const parsed = parseCSV(content);

      setDataset({
        name: file.name,
        headers: parsed.headers,
        data: parsed.data,
      });
    } catch (error) {
      setFileError(error.message || "Unable to read this CSV file.");
      setDataset(null);
    }

    event.target.value = "";
  }

  function handleSubmit(event) {
    event.preventDefault();

    const content = prompt.trim();
    if (!content && !dataset) return;

    setMessages((current) => [
      ...current,
      {
        id: crypto.randomUUID(),
        role: "user",
        content: content || "I uploaded a dataset for anomaly detection.",
        file: dataset?.name,
      },
    ]);

    setPrompt("");
    setNotice("");
    setPendingConfirmation(Boolean(dataset));
  }

  function handleConfirmation() {
    setPendingConfirmation(false);
    setNotice(
      "Confirmation recorded locally. Prediction will be available after connecting the Anomaly Detection API."
    );
  }

  return (
    <div className="anomaly-page">
      <header className="anomaly-header">
        <div>
          <h1>Anomaly Detection</h1>
          <p>Investigate unusual patterns in your financial data with AI assistance</p>
        </div>

        <div className="anomaly-status">
          <span className="status-dot" />
          Local UI
        </div>
      </header>

      <main className="anomaly-conversation">
        {messages.length === 0 ? (
          <div className="anomaly-welcome">
            <div className="anomaly-welcome-icon">
              <Icon name="bot" size={28} />
            </div>

            <h2>What would you like to detect?</h2>
            <p>
              Describe the patterns you want to investigate. You can attach a
              CSV dataset and ask the Agent to analyze it.
            </p>

            <div className="anomaly-suggestions">
              {[
                "Find unusual transactions in this dataset",
                "Detect outliers in financial indicators",
                "Analyze suspicious changes in asset prices",
              ].map((suggestion) => (
                <button
                  key={suggestion}
                  onClick={() => setPrompt(suggestion)}
                >
                  {suggestion}
                  <span>→</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="anomaly-message-list">
            {messages.map((message) => (
              <div className="anomaly-user-message" key={message.id}>
                <div className="anomaly-user-bubble">
                  {message.content}
                  {message.file && (
                    <div className="anomaly-message-file">
                      <Icon name="file" size={14} />
                      {message.file}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}

        {dataset && (
          <DatasetPreview
            dataset={dataset}
            onRemove={() => {
              setDataset(null);
              setPendingConfirmation(false);
              setNotice("");
            }}
          />
        )}

        {pendingConfirmation && (
          <section className="anomaly-confirmation">
            <div className="confirmation-icon">
              <Icon name="alert" size={19} />
            </div>

            <div className="confirmation-content">
              <strong>Review before running detection</strong>
              <p>
                Check the uploaded dataset and your request. Prediction should
                only run after you explicitly confirm.
              </p>

              <div className="confirmation-actions">
                <button
                  className="confirmation-cancel"
                  onClick={() => setPendingConfirmation(false)}
                >
                  Not now
                </button>
                <button
                  className="confirmation-approve"
                  onClick={handleConfirmation}
                >
                  <Icon name="check" size={15} />
                  Confirm
                </button>
              </div>
            </div>
          </section>
        )}

        {notice && <div className="anomaly-notice">{notice}</div>}
      </main>

      <footer className="anomaly-composer-area">
        {fileError && (
          <div className="anomaly-file-error">
            <Icon name="alert" size={15} />
            {fileError}
          </div>
        )}

        {dataset && (
          <div className="anomaly-attached-file">
            <Icon name="file" size={15} />
            <span>{dataset.name}</span>
            <span className="attached-file-meta">
              {dataset.data.length.toLocaleString()} rows
            </span>
          </div>
        )}

        <form className="anomaly-composer" onSubmit={handleSubmit}>
          <textarea
            value={prompt}
            onChange={(event) => setPrompt(event.target.value)}
            placeholder="Describe what you want the Agent to investigate..."
            rows={2}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                handleSubmit(event);
              }
            }}
          />

          <div className="anomaly-composer-toolbar">
            <div>
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv,text/csv"
                hidden
                onChange={handleFileChange}
              />

              <button
                type="button"
                className="anomaly-attach-button"
                onClick={() => fileInputRef.current?.click()}
              >
                <Icon name="upload" size={16} />
                Upload CSV
              </button>
            </div>

            <button
              type="submit"
              className="anomaly-send-button"
              disabled={!prompt.trim() && !dataset}
              aria-label="Send message"
            >
              <Icon name="send" size={17} />
            </button>
          </div>
        </form>

        <p className="anomaly-disclaimer">
          Review your dataset and confirm before running anomaly detection.
        </p>
      </footer>
    </div>
  );
}
