
import { useRef, useState } from "react";
import "./Analyze.css";

function Icon({ name, size = 18 }) {
    const paths = {
        send: <><path d="m22 2-7 20-4-9-9-4Z" /><path d="M22 2 11 13" /></>,
        paperclip: <><path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.82-2.83l8.48-8.48" /></>,
        search: <><circle cx="11" cy="11" r="8" /><path d="m21 21-4.35-4.35" /></>,
        bot: <><rect x="3" y="7" width="18" height="14" rx="3" /><path d="M12 3v4M8 13h.01M16 13h.01M9 17h6" /></>,
        file: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" /><path d="M14 2v6h6M8 13h8M8 17h8" /></>,
        chevron: <path d="m9 18 6-6-6-6" />,
        reset: (<> <path d="M3 12a9 9 0 1 0 2.64-6.36L3 8" /> <path d="M3 3v5h5" /> </>),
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

function Message({ message }) {
    const isUser = message.role === "user";

    return (
        <div className={`analyze-message ${isUser ? "user-message" : "assistant-message"}`}>
            {!isUser && (
                <div className="message-avatar">
                    <Icon name="bot" size={17} />
                </div>
            )}

            <div className="message-content">
                {!isUser && <div className="message-author">Financial Research Agent</div>}
                <div className="message-bubble">{message.content}</div>
                {message.file && (
                    <div className="message-attachment">
                        <Icon name="file" size={15} />
                        <span>{message.file}</span>
                    </div>
                )}
            </div>
        </div>
    );
}

export default function Analyze() {
    const [messages, setMessages] = useState([]);
    const [prompt, setPrompt] = useState("");
    const [webSearch, setWebSearch] = useState(false);
    const [selectedFile, setSelectedFile] = useState(null);
    const [localNotice, setLocalNotice] = useState("");
    const fileInputRef = useRef(null);

    // Artifact sẽ được đưa vào đây khi Agent API trả về kết quả.
    const [artifact] = useState(null);
    const [artifactTab, setArtifactTab] = useState("preview");

    const [showResetDialog, setShowResetDialog] = useState(false);

    function handleConfirmReset() {
        setShowResetDialog(false);

        setLocalNotice(
            "Backend chưa được kết nối. Context hiện tại chưa được reset; lịch sử chat vẫn được giữ nguyên."
        );
    }

    function handleFileChange(event) {
        const file = event.target.files?.[0];
        if (file) setSelectedFile(file);
    }

    function handleSubmit(event) {
        event.preventDefault();

        const content = prompt.trim();
        if (!content && !selectedFile) return;

        setMessages((current) => [
            ...current,
            {
                id: crypto.randomUUID(),
                role: "user",
                content: content || "Đã gửi tệp đính kèm.",
                file: selectedFile?.name,
            },
        ]);

        setPrompt("");
        setSelectedFile(null);
        setLocalNotice(
            "Tin nhắn hiện chỉ được hiển thị ở giao diện local. Agent Backend chưa được kết nối."
        );

        if (fileInputRef.current) fileInputRef.current.value = "";
    }

    return (
        <div className={`analyze-page ${artifact ? "has-artifact" : ""}`}>
            <section className="analyze-chat">
                <header className="analyze-header">
                    <div>
                        <h1>Financial Research Agent</h1>
                        <p>Research, analyze and create financial reports</p>
                    </div>
                    <div className="agent-status">
                        <span className="status-dot" />
                        Local UI
                    </div>
                </header>

                <div className="analyze-conversation">
                    {messages.length === 0 ? (
                        <div className="analyze-welcome">
                            <div className="welcome-icon">
                                <Icon name="bot" size={28} />
                            </div>
                            <h2>What would you like to research?</h2>
                            <p>
                                Ask about markets, companies, financial trends, or upload
                                documents for analysis.
                            </p>

                            <div className="prompt-suggestions">
                                {[
                                    "Analyze the latest trends in the gold market",
                                    "Compare the financial performance of two companies",
                                    "Summarize the key risks in this financial report",
                                ].map((suggestion) => (
                                    <button
                                        className="suggestion-button"
                                        key={suggestion}
                                        onClick={() => setPrompt(suggestion)}
                                    >
                                        <span>{suggestion}</span>
                                        <Icon name="chevron" size={16} />
                                    </button>
                                ))}
                            </div>
                        </div>
                    ) : (
                        <div className="message-list">
                            {messages.map((message) => (
                                <Message key={message.id} message={message} />
                            ))}
                        </div>
                    )}
                </div>

                <div className="analyze-composer-area">
                    {localNotice && (
                        <div className="local-notice">
                            {localNotice}
                        </div>
                    )}

                    {selectedFile && (
                        <div className="selected-file">
                            <Icon name="file" size={15} />
                            <span>{selectedFile.name}</span>
                            <button
                                type="button"
                                onClick={() => setSelectedFile(null)}
                                aria-label="Remove attachment"
                            >
                                ×
                            </button>
                        </div>
                    )}

                    <form className="analyze-composer" onSubmit={handleSubmit}>
                        <textarea
                            value={prompt}
                            onChange={(event) => setPrompt(event.target.value)}
                            placeholder="Ask anything about financial markets..."
                            rows={2}
                            onKeyDown={(event) => {
                                if (event.key === "Enter" && !event.shiftKey) {
                                    event.preventDefault();
                                    handleSubmit(event);
                                }
                            }}
                        />

                        <div className="composer-toolbar">
                            <div className="composer-tools">
                                <input
                                    ref={fileInputRef}
                                    type="file"
                                    hidden
                                    onChange={handleFileChange}
                                />
                                <button
                                    type="button"
                                    className="composer-tool"
                                    onClick={() => fileInputRef.current?.click()}
                                    aria-label="Attach file"
                                    title="Attach file"
                                >
                                    <Icon name="paperclip" size={17} />
                                    <span>Attach</span>
                                </button>

                                <button
                                    type="button"
                                    className={`composer-tool ${webSearch ? "tool-active" : ""}`}
                                    onClick={() => setWebSearch((value) => !value)}
                                    aria-pressed={webSearch}
                                >
                                    <Icon name="search" size={16} />
                                    <span>Web Search</span>
                                </button>
                            </div>

                            <button
                                type="submit"
                                className="send-button"
                                disabled={!prompt.trim() && !selectedFile}
                                aria-label="Send message"
                            >
                                <Icon name="send" size={17} />
                            </button>
                        </div>
                    </form>

                    <p className="composer-disclaimer">
                        AI-generated analysis may contain errors. Verify important information.
                    </p>
                </div>
            </section>

            {artifact && (
                <aside className="artifact-panel">
                    <header className="artifact-header">
                        <div>
                            <span className="artifact-eyebrow">GENERATED ARTIFACT</span>
                            <h2>{artifact.title}</h2>
                        </div>
                        <span className="artifact-version">v{artifact.version}</span>
                    </header>

                    <div className="artifact-tabs">
                        <button
                            className={artifactTab === "preview" ? "active" : ""}
                            onClick={() => setArtifactTab("preview")}
                        >
                            Preview
                        </button>
                        <button
                            className={artifactTab === "code" ? "active" : ""}
                            onClick={() => setArtifactTab("code")}
                        >
                            Code
                        </button>
                    </div>

                    <div className="artifact-body">
                        {artifactTab === "preview" ? (
                            <iframe title="Artifact preview" srcDoc={artifact.html} />
                        ) : (
                            <pre><code>{artifact.html}</code></pre>
                        )}
                    </div>
                </aside>
            )}
            <aside className="analyze-sidebar">
                <div className="analyze-sidebar-heading">
                    <span>AGENT CONTEXT</span>
                </div>

                <div className="context-card">
                    <div className="context-indicator" />
                    <div>
                        <div className="context-title">Current context</div>
                        <div className="context-description">Active segment</div>
                    </div>
                </div>

                <div className="analyze-sidebar-bottom">
                    <button
                        type="button"
                        className="reset-context-button"
                        onClick={() => setShowResetDialog(true)}
                    >
                        <Icon name="reset" size={16} />
                        <span>Reset Context</span>
                    </button>

                    <p>
                        Start a fresh context while preserving your conversation history
                        and long-term memory.
                    </p>
                </div>
            </aside>
            {showResetDialog && (
                <div
                    className="reset-dialog-overlay"
                    onClick={() => setShowResetDialog(false)}
                >
                    <div
                        className="reset-dialog"
                        role="dialog"
                        aria-modal="true"
                        aria-labelledby="reset-dialog-title"
                        onClick={(event) => event.stopPropagation()}
                    >
                        <div className="reset-dialog-icon">
                            <Icon name="reset" size={22} />
                        </div>

                        <h2 id="reset-dialog-title">Reset context?</h2>

                        <p>
                            The current context will be summarized and a new
                            context segment will be started.
                            Your conversation history and long-term memory
                            will remain unchanged.
                        </p>

                        <div className="reset-dialog-actions">
                            <button
                                type="button"
                                className="reset-cancel-button"
                                onClick={() => setShowResetDialog(false)}
                            >
                                Cancel
                            </button>

                            <button
                                type="button"
                                className="reset-confirm-button"
                                onClick={handleConfirmReset}
                            >
                                Confirm
                            </button>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}
