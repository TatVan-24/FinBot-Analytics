import { useEffect, useMemo, useRef, useState } from "react";
import {
  getDocuments,
  uploadDocument,
  requestDocumentDeletionConfirmation,
  cancelDocumentDeletionConfirmation,
  deleteDocument as deleteDocumentApi,
  getDeletionOperation,
  getDeletionOperations,
  retryDeletionOperation,
} from "../../services/api";
import "./Documents.css";
import { APP_ENV_LABEL } from "../../services/api";

function mapDocument(document) {
  return {
    id: document.id,
    name: document.filename,
    type: document.file_extension.toUpperCase(),
    size: document.size_bytes,
    status:
      document.status.charAt(0).toUpperCase() +
      document.status.slice(1),
    uploadedAt: document.created_at.slice(0, 10),
  };
}

const SUPPORTED_TYPES = ["pdf", "txt", "md", "csv"];

function Icon({ name, size = 18 }) {
  const paths = {
    search: <><circle cx="11" cy="11" r="8" /><path d="m21 21-4.35-4.35" /></>,
    file: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" /><path d="M14 2v6h6" /></>,
    upload: <><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><path d="m17 8-5-5-5 5M12 3v12" /></>,
    trash: <><path d="M3 6h18M8 6V4h8v2m3 0-1 14H6L5 6" /><path d="M10 11v5M14 11v5" /></>,
    eye: <><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" /><circle cx="12" cy="12" r="3" /></>,
    bot: <><rect x="3" y="7" width="18" height="14" rx="3" /><path d="M12 3v4M8 13h.01M16 13h.01M9 17h6" /></>,
    send: <><path d="m22 2-7 20-4-9-9-4Z" /><path d="M22 2 11 13" /></>,
    close: <path d="m18 6-12 12M6 6l12 12" />,
  };

  return (
    <svg width={size} height={size} viewBox="0 0 24 24"
      fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {paths[name]}
    </svg>
  );
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function DocumentPreview({ document, onClose }) {
  if (!document) return null;

  return (
    <div className="document-modal-backdrop" onMouseDown={onClose}>
      <section
        className="document-preview-modal"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <header>
          <div>
            <span>DOCUMENT DETAILS</span>
            <h2>{document.name}</h2>
          </div>
          <button onClick={onClose} aria-label="Close preview">
            <Icon name="close" />
          </button>
        </header>

        <div className="document-detail-content">
          <div className="document-detail-icon">
            <Icon name="file" size={28} />
          </div>
          <h3>{document.name}</h3>
          <p>Preview and content retrieval will be available after backend integration.</p>

          <dl>
            <div><dt>Document ID</dt><dd>{document.id}</dd></div>
            <div><dt>Format</dt><dd>{document.type}</dd></div>
            <div><dt>Size</dt><dd>{formatSize(document.size)}</dd></div>
            <div><dt>Status</dt><dd>{document.status}</dd></div>
            <div><dt>Uploaded</dt><dd>{document.uploadedAt}</dd></div>
          </dl>
        </div>
      </section>
    </div>
  );
}

export default function Documents() {
  const [documents, setDocuments] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("All types");
  const [statusFilter, setStatusFilter] = useState("All statuses");
  const [selectedDocument, setSelectedDocument] = useState(null);
  const [chatPrompt, setChatPrompt] = useState("");
  const [chatNotice, setChatNotice] = useState("");
  const [uploadNotice, setUploadNotice] = useState("");
  const [pendingDeletion, setPendingDeletion] = useState(null);

  useEffect(() => {
    async function loadDocuments() {
      try {
        setIsLoading(true);
        setLoadError("");

        const [response, deletionResponse] = await Promise.all([
          getDocuments(),
          getDeletionOperations(),
        ]);
        setDocuments(response.items.map(mapDocument));
        const recoverableOperation = deletionResponse.items.find(
          (operation) => ["pending", "failed"].includes(operation.status)
        );
        if (recoverableOperation) {
          setPendingDeletion({
            operationId: recoverableOperation.id,
            documentId: recoverableOperation.document_id,
          });
          setUploadNotice(
            recoverableOperation.status === "pending"
              ? "A document deletion is waiting to resume."
              : "A previous document deletion failed and can be retried."
          );
        }
      } catch (error) {
        setLoadError(error.message);
      } finally {
        setIsLoading(false);
      }
    }

    loadDocuments();
  }, []);

  const fileInputRef = useRef(null);

  const filteredDocuments = useMemo(() => {
    return documents.filter((document) => {
      const matchesSearch =
        document.name.toLowerCase().includes(search.toLowerCase()) ||
        document.id.toLowerCase().includes(search.toLowerCase());

      const matchesType =
        typeFilter === "All types" || document.type === typeFilter;

      const matchesStatus =
        statusFilter === "All statuses" || document.status === statusFilter;

      return matchesSearch && matchesType && matchesStatus;
    });
  }, [documents, search, typeFilter, statusFilter]);

  async function handleUpload(event) {
    const files = Array.from(event.target.files || []);
    if (!files.length) return;

    const uploaded = [];
    const failed = [];

    for (const file of files) {
      const extension = file.name.split(".").pop()?.toLowerCase();

      if (!SUPPORTED_TYPES.includes(extension)) {
        failed.push(`${file.name}: unsupported file type`);
        continue;
      }

      if (file.size === 0) {
        failed.push(`${file.name}: empty file`);
        continue;
      }

      if (file.size > 10 * 1024 * 1024) {
        failed.push(`${file.name}: exceeds 10 MB`);
        continue;
      }

      try {
        const document = await uploadDocument(file);
        uploaded.push(mapDocument(document));
      } catch (error) {
        failed.push(`${file.name}: ${error.message}`);
      }
    }

    if (uploaded.length) {
      setDocuments((current) => [...uploaded, ...current]);
    }

    setUploadNotice(
      [
        uploaded.length
          ? `${uploaded.length} file(s) uploaded successfully.`
          : "",
        ...failed,
      ].filter(Boolean).join(" ")
    );

    event.target.value = "";
  }

  async function deleteDocument(id) {
    let confirmation;
    try {
      confirmation = await requestDocumentDeletionConfirmation(id);
      const approved = window.confirm(
        "Archive and permanently remove this document from active storage?"
      );

      if (!approved) {
        await cancelDocumentDeletionConfirmation(id, confirmation.lock_token);
        return;
      }

      let result = await deleteDocumentApi(id, confirmation.lock_token);
      if (result.status === "pending") {
        setPendingDeletion({ operationId: result.operation_id, documentId: id });
        setUploadNotice("Deletion is waiting for active ingestion jobs to finish...");
        for (let attempt = 0; attempt < 30; attempt += 1) {
          await new Promise((resolve) => window.setTimeout(resolve, 1000));
          const operation = await getDeletionOperation(result.operation_id);
          if (operation.status === "completed") {
            result = operation;
            break;
          }
          if (operation.status === "failed") {
            throw new Error(operation.error_message || "Deletion failed; retry is available.");
          }
          try {
            result = await retryDeletionOperation(result.operation_id);
            if (result.status === "completed") break;
          } catch {
            // The owner-level gate may still be draining; retry after the next poll.
          }
        }
      }

      if (result.status !== "completed") {
        setUploadNotice(`Deletion is still pending. Operation: ${result.operation_id}`);
        return;
      }

      setDocuments((current) => current.filter((item) => item.id !== id));
      setPendingDeletion(null);
      if (selectedDocument?.id === id) setSelectedDocument(null);
      setUploadNotice("Document archived, verified and deleted successfully.");
    } catch (error) {
      if (error.details?.operation_id) {
        setPendingDeletion({ operationId: error.details.operation_id, documentId: id });
      }
      setUploadNotice(`Failed to delete document: ${error.message}`);
    }
  }

  async function handleRetryPendingDeletion() {
    if (!pendingDeletion) return;
    try {
      const result = await retryDeletionOperation(pendingDeletion.operationId);
      if (result.status === "completed") {
        setDocuments((current) => current.filter((item) => item.id !== pendingDeletion.documentId));
        if (selectedDocument?.id === pendingDeletion.documentId) setSelectedDocument(null);
        setPendingDeletion(null);
        setUploadNotice("Document archived, verified and deleted successfully.");
        return;
      }
      setUploadNotice("Deletion is still waiting for active ingestion jobs to finish.");
    } catch (error) {
      setUploadNotice(`Deletion retry: ${error.message}`);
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
    <div className="documents-page">
      <header className="documents-header">
        <div>
          <h1>Documents</h1>
          <p>Manage the knowledge sources used across your workspace</p>
        </div>
        <span className="documents-local-status">{APP_ENV_LABEL} environment</span>
      </header>

      <div className="documents-content">
        <section className="documents-main">
          <div className="documents-summary">
            <div>
              <span>Total documents</span>
              <strong>{documents.length}</strong>
            </div>
            <div>
              <span>Ready</span>
              <strong>{documents.filter((item) => item.status === "Ready").length}</strong>
            </div>
            <div>
              <span>Processing</span>
              <strong>{documents.filter((item) => item.status === "Processing").length}</strong>
            </div>
          </div>

          <div className="documents-toolbar">
            <div className="documents-search">
              <Icon name="search" size={17} />
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search documents..."
              />
            </div>

            <select value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)}>
              <option>All types</option>
              {["PDF", "CSV", "TXT", "MD"].map((type) => (
                <option key={type}>{type}</option>
              ))}
            </select>

            <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
              <option>All statuses</option>
              {["Uploaded", "Processing", "Ready", "Failed"].map((status) => (
                <option key={status}>{status}</option>
              ))}
            </select>

            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.txt,.md,.csv"
              multiple
              hidden
              onChange={handleUpload}
            />

            <button
              className="documents-upload-button"
              onClick={() => fileInputRef.current?.click()}
            >
              <Icon name="upload" size={16} />
              Upload
            </button>
          </div>

          {uploadNotice && (
            <div className="documents-notice">
              {uploadNotice}
              {pendingDeletion && (
                <button type="button" onClick={handleRetryPendingDeletion}>
                  Retry deletion
                </button>
              )}
            </div>
          )}

          <div className="documents-table-wrap">
            <table className="documents-table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Type</th>
                  <th>Size</th>
                  <th>Status</th>
                  <th>Uploaded</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {isLoading ? (
                  <tr>
                    <td colSpan="6">Loading documents...</td>
                  </tr>
                ) : loadError ? (
                  <tr>
                    <td colSpan="6">
                      Failed to load documents: {loadError}
                    </td>
                  </tr>
                ) : filteredDocuments.map((document) => (
                  <tr key={document.id}>
                    <td>
                      <div className="document-name-cell">
                        <span className="document-row-icon">
                          <Icon name="file" size={16} />
                        </span>
                        <div>
                          <strong>{document.name}</strong>
                          <small>{document.id}</small>
                        </div>
                      </div>
                    </td>
                    <td>{document.type}</td>
                    <td>{formatSize(document.size)}</td>
                    <td>
                      <span className={`document-status ${document.status.toLowerCase()}`}>
                        {document.status}
                      </span>
                    </td>
                    <td>{document.uploadedAt}</td>
                    <td>
                      <div className="document-row-actions">
                        <button title="Details" onClick={() => setSelectedDocument(document)}>
                          <Icon name="eye" size={16} />
                        </button>
                        <button title="Delete" onClick={() => deleteDocument(document.id)}>
                          <Icon name="trash" size={16} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            {!isLoading && !loadError && filteredDocuments.length === 0 && (
              <div className="documents-empty">
                <Icon name="file" size={26} />
                <strong>No documents found</strong>
                <p>Try changing your filters or upload a document.</p>
              </div>
            )}
          </div>
        </section>

        <aside className="documents-agent-panel">
          <div className="documents-agent-heading">
            <div className="documents-agent-icon"><Icon name="bot" size={19} /></div>
            <div>
              <h2>Document Assistant</h2>
              <p>Work with your knowledge sources</p>
            </div>
          </div>

          <div className="documents-agent-body">
            <div className="documents-agent-welcome">
              <strong>What do you need?</strong>
              <p>Ask the Agent to find, explain or organize your documents.</p>
            </div>

            {[
              "Find documents about gold",
              "Summarize my latest uploaded report",
              "Which documents are ready for analysis?",
            ].map((suggestion) => (
              <button
                className="document-chat-suggestion"
                key={suggestion}
                onClick={() => setChatPrompt(suggestion)}
              >
                {suggestion}
              </button>
            ))}

            {chatNotice && <div className="document-chat-notice">{chatNotice}</div>}
          </div>

          <form className="document-chat-composer" onSubmit={handleChatSubmit}>
            <textarea
              value={chatPrompt}
              onChange={(event) => setChatPrompt(event.target.value)}
              placeholder="Ask about your documents..."
              rows={3}
            />
            <div>
              <span>Agent integration pending</span>
              <button type="submit" disabled={!chatPrompt.trim()} aria-label="Send request">
                <Icon name="send" size={16} />
              </button>
            </div>
          </form>
        </aside>
      </div>

      <DocumentPreview
        document={selectedDocument}
        onClose={() => setSelectedDocument(null)}
      />
    </div>
  );
}
