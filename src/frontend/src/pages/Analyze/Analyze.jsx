import { useCallback, useEffect, useRef, useState } from "react";
import {
    createMessage,
    getCurrentConversation,
    getCurrentProcessingGate,
    getDocument,
    resetCurrentContext,
    uploadDocument,
} from "../../services/api";
import "./Analyze.css";

function Icon({ name, size = 18 }) {
    const paths = {
        send: <><path d="m22 2-7 20-4-9-9-4Z" /><path d="M22 2 11 13" /></>,
        paperclip: <path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.82-2.83l8.48-8.48" />,
        search: <><circle cx="11" cy="11" r="8" /><path d="m21 21-4.35-4.35" /></>,
        bot: <><rect x="3" y="7" width="18" height="14" rx="3" /><path d="M12 3v4M8 13h.01M16 13h.01M9 17h6" /></>,
        file: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" /><path d="M14 2v6h6M8 13h8M8 17h8" /></>,
        reset: <><path d="M3 12a9 9 0 1 0 2.64-6.36L3 8" /><path d="M3 3v5h5" /><path d="M12 7v5l3 2" /></>,
    };
    return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

function normalizeMessage(message) {
    return {
        ...message,
        id: message.id ?? crypto.randomUUID(),
        content: message.content ?? "",
        attachments: Array.isArray(message.attachments) ? message.attachments : [],
    };
}

function dateLabel(value) {
    const date = new Date(value);
    return date.toLocaleDateString(undefined, {
        weekday: "long", year: "numeric", month: "long", day: "numeric",
    });
}

function Message({ message }) {
    const isUser = message.role === "user";
    return (
        <div className={`analyze-message ${isUser ? "user-message" : "assistant-message"}`}>
            {!isUser && <div className="message-avatar"><Icon name="bot" size={17} /></div>}
            <div className="message-content">
                {!isUser && <div className="message-author">FinBot Research Agent</div>}
                <div className="message-bubble">{message.content}</div>
                {message.fileNames?.length > 0 && <div className="message-attachment"><Icon name="file" size={15} /><span>{message.fileNames.join(", ")}</span></div>}
                <div className="message-timestamp">{new Date(message.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</div>
            </div>
        </div>
    );
}

function MessageTimeline({ messages }) {
    return (
        <div className="message-list">
            {messages.map((message, index) => {
                const currentDate = new Date(message.created_at).toLocaleDateString();

                const previousDate = index > 0
                    ? new Date(messages[index - 1].created_at).toLocaleDateString()
                    : null;

                const showDate = currentDate !== previousDate;

                return (
                    <div key={message.id}>
                        {showDate && (
                            <div className="message-date-divider">
                                <span>{dateLabel(message.created_at)}</span>
                            </div>
                        )}

                        <Message message={message} />
                    </div>
                );
            })}
        </div>
    );
}

export default function Analyze() {
    const [conversation, setConversation] = useState(null);
    const [activeContext, setActiveContext] = useState(null);
    const [messages, setMessages] = useState([]);
    const [prompt, setPrompt] = useState("");
    const [webSearch, setWebSearch] = useState(false);
    const [selectedFile, setSelectedFile] = useState(null);
    const [isLoading, setIsLoading] = useState(true);
    const [isSending, setIsSending] = useState(false);
    const [isResetting, setIsResetting] = useState(false);
    const [showResetDialog, setShowResetDialog] = useState(false);
    const [localNotice, setLocalNotice] = useState("");
    const [backendStatus, setBackendStatus] = useState("Connecting...");
    const fileInputRef = useRef(null);
    const conversationEndRef = useRef(null);
    const artifact = null;
    const [artifactTab, setArtifactTab] = useState("preview");

    const [processingGate, setProcessingGate] = useState(null);

    const refreshProcessingGate = useCallback(async () => {
        try {
            const result = await getCurrentProcessingGate();

            if (
                !result ||
                typeof result.is_locked !== "boolean" ||
                !Number.isInteger(result.active_job_count) ||
                result.active_job_count < 0
            ) {
                throw new Error("Invalid processing gate response.");
            }

            setProcessingGate(result);
            return result;
        } catch {
            setProcessingGate(null);
            return null;
        }
    }, []);

    const hydrateConversation = useCallback(async (data) => {
        const normalized = await Promise.all((data.messages ?? []).map(async (raw) => {
            const message = normalizeMessage(raw);
            const fileNames = await Promise.all(message.attachments.map(async (documentId) => {
                try {
                    const document = await getDocument(documentId);
                    return document.filename ?? document.id ?? documentId;
                } catch {
                    return documentId;
                }
            }));
            return { ...message, fileNames };
        }));
        setConversation(data);
        setActiveContext(data.active_context ?? null);
        setMessages(normalized);
    }, []);

 
  // Initialize current conversation.
  useEffect(() => {
    let cancelled = false;

    async function initialize() {
      try {
        const data = await getCurrentConversation();

        if (!cancelled) {
          await hydrateConversation(data);
          setBackendStatus("Backend connected");
        }
      } catch (error) {
        if (!cancelled) {
          setLocalNotice(`Could not load conversation: ${error.message}`);
          setBackendStatus("Backend unavailable");
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    }

    initialize();

    return () => {
      cancelled = true;
    };
  }, [hydrateConversation]);

  // Poll processing gate while locked; refresh when the window regains focus.
  useEffect(() => {
    let cancelled = false;
    let intervalId = null;

    async function checkGate() {
      if (cancelled) return;

      await refreshProcessingGate();
    }

    function handleFocus() {
      checkGate();
    }

    checkGate();

    window.addEventListener("focus", handleFocus);

    if (processingGate === null || processingGate.is_locked) {
      intervalId = window.setInterval(checkGate, 3000);
    }

    return () => {
      cancelled = true;
      window.removeEventListener("focus", handleFocus);

      if (intervalId !== null) {
        window.clearInterval(intervalId);
      }
    };
  }, [processingGate, refreshProcessingGate]);

  // Keep the latest message visible.
  useEffect(() => {
    conversationEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

    useEffect(() => {
        conversationEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }, [messages]);

    function handleFileChange(event) {
        const file = event.target.files?.[0];
        if (file) { setSelectedFile(file); setLocalNotice(""); }
    }

    async function handleSubmit(event) {
        event.preventDefault();
        const content = prompt.trim();
        if (
            (!content && !selectedFile) ||
            isSending ||
            !conversation ||
            !processingGate ||
            processingGate.is_locked
        ) {
            return;
        }
        setIsSending(true);
        setLocalNotice("");
        try {
            let attachments = [];
            let fileNames = [];
            if (selectedFile) {
                const uploadedDocument = await uploadDocument(selectedFile);
                attachments = [uploadedDocument.id];
                fileNames = [uploadedDocument.filename ?? selectedFile.name];
            }
            const savedMessage = await createMessage(conversation.id, {
                role: "user",
                content: content || "Đã gửi tệp đính kèm.",
                attachments,
                metadata: { web_search: webSearch },
            });
            setMessages((current) => [...current, { ...normalizeMessage(savedMessage), fileNames }]);
            setPrompt("");
            setSelectedFile(null);
            if (fileInputRef.current) fileInputRef.current.value = "";
            const latest = await getCurrentConversation();
            setConversation(latest);
            setActiveContext(latest.active_context ?? null);
        } catch (error) {
            await refreshProcessingGate();
            setLocalNotice(`Could not send message: ${error.message}`);
        } finally {
            setIsSending(false);
        }
    }

    async function handleResetContext() {
        setIsResetting(true);
        setLocalNotice("");
        try {
            const result = await resetCurrentContext();
            await hydrateConversation(result);
            setPrompt("");
            setSelectedFile(null);
            if (fileInputRef.current) fileInputRef.current.value = "";
            setShowResetDialog(false);
        } catch (error) {
            setLocalNotice(`Could not reset context: ${error.message}`);
        } finally {
            setIsResetting(false);
        }
    }

    return (
        <div className={`analyze-page ${artifact ? "has-artifact" : ""}`}>
            <section className="analyze-chat">
                <header className="analyze-header">
                    <div>
                        <h1>FinBot Research Agent</h1>
                        <p>One continuous conversation · Full message history is preserved</p>
                    </div>
                    <div className="agent-status"><span className="status-dot" />{backendStatus}</div>
                </header>

                <div className="analyze-conversation">
                    {isLoading ? <div className="analyze-empty-state">Loading conversation...</div> : messages.length === 0 ? (
                        <div className="analyze-welcome">
                            <div className="welcome-icon"><Icon name="bot" size={28} /></div>
                            <h2>What would you like to research?</h2>
                            <p>Ask about markets, companies, financial trends, or upload documents for analysis.</p>
                            <div className="prompt-suggestions">
                                {["Analyze the latest trends in the gold market", "Compare the financial performance of two companies", "Summarize the key risks in this financial report"].map((suggestion) => (
                                    <button className="suggestion-button" key={suggestion} onClick={() => setPrompt(suggestion)}><span>{suggestion}</span></button>
                                ))}
                            </div>
                        </div>
                    ) : <><MessageTimeline messages={messages} /><div ref={conversationEndRef} /></>}
                </div>

                <div className="analyze-composer-area">
                    {processingGate?.is_locked && (
                        <div className="local-notice">
                            Đang xử lý {processingGate.active_job_count} tài liệu.
                            Bạn vẫn có thể soạn tin nhắn; chức năng gửi sẽ mở lại khi xử lý hoàn tất.
                        </div>
                    )}

                    {processingGate === null && (
                        <div className="local-notice">
                            Chưa xác minh được trạng thái xử lý. Chức năng gửi đang tạm khóa.
                        </div>
                    )}

                    {localNotice && <div className="local-notice">{localNotice}</div>}
                    {selectedFile && <div className="selected-file"><Icon name="file" size={15} /><span>{selectedFile.name}</span><button type="button" onClick={() => { setSelectedFile(null); if (fileInputRef.current) fileInputRef.current.value = ""; }} aria-label="Remove attachment">×</button></div>}
                    <form className="analyze-composer" onSubmit={handleSubmit}>
                        <textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} placeholder="Ask anything about financial markets..." rows={2} disabled={isSending || isLoading} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); handleSubmit(event); } }} />
                        <div className="composer-toolbar">
                            <div className="composer-tools">
                                <input ref={fileInputRef} type="file" accept=".pdf,.txt,.md" hidden onChange={handleFileChange} />
                                <button type="button" className="composer-tool" onClick={() => fileInputRef.current?.click()} disabled={isSending}><Icon name="paperclip" size={17} /><span>Attach</span></button>
                                <button type="button" className={`composer-tool ${webSearch ? "tool-active" : ""}`} onClick={() => setWebSearch((value) => !value)} aria-pressed={webSearch} disabled={isSending}><Icon name="search" size={16} /><span>Web Search</span></button>
                            </div>
                            <button type="submit" className="send-button" disabled={(!prompt.trim() && !selectedFile) || isSending || !conversation || !processingGate || processingGate.is_locked} aria-label="Send message"><Icon name="send" size={17} /></button>
                        </div>
                    </form>
                    <p className="composer-disclaimer">{isSending ? "Sending message..." : "Messages and attachments are saved to your conversation."}</p>
                </div>
            </section>

            {artifact && <aside className="artifact-panel"><header className="artifact-header"><div><span className="artifact-eyebrow">GENERATED ARTIFACT</span><h2>{artifact.title}</h2></div><span className="artifact-version">v{artifact.version}</span></header><div className="artifact-tabs"><button className={artifactTab === "preview" ? "active" : ""} onClick={() => setArtifactTab("preview")}>Preview</button><button className={artifactTab === "code" ? "active" : ""} onClick={() => setArtifactTab("code")}>Code</button></div><div className="artifact-body">{artifactTab === "preview" ? <iframe title="Artifact preview" srcDoc={artifact.html} /> : <pre><code>{artifact.html}</code></pre>}</div></aside>}

            <aside className="analyze-sidebar">
                <div>
                    <div className="analyze-sidebar-heading">WORKING CONTEXT</div>
                    <div className="context-card"><span className="context-indicator" /><div><div className="context-title">Context {activeContext?.sequence_number ?? 1}</div><div className="context-description">{activeContext?.status === "active" ? "Active working memory" : "Ready"}</div></div></div>
                    {activeContext?.carryover_summary && <div className="carryover-note"><strong>Carryover summary</strong><p>{activeContext.carryover_summary}</p></div>}
                </div>
                <div className="analyze-sidebar-bottom">
                    <button type="button" className="reset-context-button" onClick={() => setShowResetDialog(true)} disabled={!conversation || isResetting}><Icon name="reset" size={16} /><span>Reset Context</span></button>
                    <p>Starts a new working context while preserving the complete conversation history.</p>
                </div>
            </aside>

            {showResetDialog && <div className="reset-dialog-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setShowResetDialog(false); }}>
                <section className="reset-dialog" role="dialog" aria-modal="true" aria-labelledby="reset-dialog-title">
                    <div className="reset-dialog-icon"><Icon name="reset" size={20} /></div>
                    <h2 id="reset-dialog-title">Reset working context?</h2>
                    <p>Your current context will be closed and a new one will start. The full conversation and messages will remain visible. A compact carryover summary will be kept for continuity.</p>
                    <div className="reset-dialog-actions"><button type="button" className="reset-cancel-button" onClick={() => setShowResetDialog(false)} disabled={isResetting}>Cancel</button><button type="button" className="reset-confirm-button" onClick={handleResetContext} disabled={isResetting}>{isResetting ? "Resetting..." : "Reset Context"}</button></div>
                </section>
            </div>}
        </div>
    );
}