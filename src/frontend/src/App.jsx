
import { useEffect, useState } from "react";
import "./App.css";
import Workspace from "./pages/Workspace/Workspace";
import Analyze from "./pages/Analyze/Analyze";
import Anomaly from "./pages/Anomaly/Anomaly";
import Reports from "./pages/Reports/Reports";
import Documents from "./pages/Documents/Documents";
import BackendStatus from "./components/BackendStatus";

const NAV_ITEMS = [
  { id: "workspace", label: "Workspace", icon: "grid" },
  { id: "analyze", label: "Analyze", icon: "message" },
  { id: "anomaly", label: "Anomaly Detection", icon: "activity" },
  { id: "reports", label: "Reports", icon: "file" },
  { id: "documents", label: "Documents", icon: "folder" },
];

function Icon({ name, size = 20 }) {
  const common = {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.8,
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": true,
  };

  const paths = {
    grid: (
      <>
        <rect x="3" y="3" width="7" height="7" rx="1" />
        <rect x="14" y="3" width="7" height="7" rx="1" />
        <rect x="3" y="14" width="7" height="7" rx="1" />
        <rect x="14" y="14" width="7" height="7" rx="1" />
      </>
    ),
    message: (
      <>
        <path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8v.5Z" />
      </>
    ),
    activity: (
      <>
        <path d="M22 12h-4l-3 9L9 3l-3 9H2" />
      </>
    ),
    file: (
      <>
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z" />
        <path d="M14 2v6h6M8 13h8M8 17h8" />
      </>
    ),
    folder: (
      <>
        <path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z" />
      </>
    ),
    sun: (
      <>
        <circle cx="12" cy="12" r="4" />
        <path d="M12 2v2M12 20v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42" />
      </>
    ),
    moon: (
      <path d="M20.9 13A9 9 0 0 1 11 3.1 9 9 0 1 0 20.9 13Z" />
    ),
    menu: (
      <>
        <path d="M4 6h16M4 12h16M4 18h16" />
      </>
    ),
    close: (
      <>
        <path d="m18 6-12 12M6 6l12 12" />
      </>
    ),
  };

  return <svg {...common}>{paths[name]}</svg>;
}

function Sidebar({ activePage, onNavigate, isOpen, onClose }) {
  return (
    <>
      <div
        className={`sidebar-scrim ${isOpen ? "visible" : ""}`}
        onClick={onClose}
      />

      <aside className={`sidebar ${isOpen ? "sidebar-open" : ""}`}>
        <div className="sidebar-brand">
          <div className="brand-mark" aria-hidden="true"><span>F</span><span>B</span></div>
          <div className="brand-copy">
            <span className="brand-name" aria-label="FinBot Analytics"><span className="brand-fin">Fin</span><span className="brand-bot">Bot</span><span className="brand-analytics">Analytics</span></span>
            <span className="brand-caption">Financial Intelligence</span>
          </div>
          <button
            className="icon-button sidebar-close"
            onClick={onClose}
            aria-label="Close navigation"
          >
            <Icon name="close" />
          </button>
        </div>

        <div className="sidebar-section-label">PLATFORM</div>

        <nav className="nav-list" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              className={`nav-item ${
                activePage === item.id ? "nav-item-active" : ""
              }`}
              onClick={() => {
                onNavigate(item.id);
                onClose();
              }}
            >
              <Icon name={item.icon} />
              <span>{item.label}</span>
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <div className="sidebar-status">
            <span className="status-indicator" />
            <div>
              <div className="status-title">Platform status</div>
              <div className="status-description">Local environment</div>
            </div>
          </div>

          <div className="sidebar-footer">
            <div className="user-avatar">G</div>
            <div className="user-info">
              <span className="user-name">Guest User</span>
              <span className="user-role">Local preview</span>
            </div>
          </div>
        </div>
      </aside>
    </>
  );
}

function Topbar({ title, theme, onToggleTheme, onOpenSidebar }) {
  return (
    <header className="topbar">
      <div className="topbar-left">
        <button
          className="icon-button mobile-menu"
          onClick={onOpenSidebar}
          aria-label="Open navigation"
        >
          <Icon name="menu" />
        </button>
        <div className="breadcrumb">
          <span className="breadcrumb-root">Platform</span>
          <span className="breadcrumb-separator">/</span>
          <span className="breadcrumb-current">{title}</span>
        </div>
      </div>

      <div className="topbar-actions">
        <span className="environment-label">LOCAL</span>
        <BackendStatus />
        <button
          className="icon-button theme-toggle"
          onClick={onToggleTheme}
          aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}
          title={`Switch to ${theme === "light" ? "dark" : "light"} mode`}
        >
          <Icon name={theme === "light" ? "moon" : "sun"} />
        </button>
      </div>
    </header>
  );
}

function PagePlaceholder({ page }) {
  const descriptions = {
    workspace:
      "Monitor financial markets, track assets, and explore market information.",
    analyze:
      "Research financial topics and work with the FinBot Research Agent.",
    anomaly:
      "Upload financial datasets and detect unusual patterns in your data.",
    reports:
      "Create, review, and manage your financial analysis reports.",
    documents:
      "Manage the documents and data sources used across your workspace.",
  };

  return (
    <section className="page-content">
      <div className="page-heading">
        <div>
          <div className="eyebrow">FINBOT ANALYTICS PLATFORM</div>
          <h1>{page.label}</h1>
          <p>{descriptions[page.id]}</p>
        </div>
      </div>

      <div className="placeholder-panel">
        <div className="placeholder-icon">
          <Icon name={page.icon} size={26} />
        </div>
        <h2>{page.label} is ready for development</h2>
        <p>
          The application shell is in place. We will implement this module
          incrementally.
        </p>
      </div>
    </section>
  );
}

export default function App() {
  const [activePage, setActivePage] = useState("workspace");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [theme, setTheme] = useState(() => {
    return localStorage.getItem("finbot-analytics-theme") || localStorage.getItem("financial-analysis-theme") || "light";
  });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("finbot-analytics-theme", theme);
  }, [theme]);

  const currentPage =
    NAV_ITEMS.find((item) => item.id === activePage) || NAV_ITEMS[0];

  function toggleTheme() {
    setTheme((current) => (current === "light" ? "dark" : "light"));
  }

  return (
    <div className="app-shell">
      <Sidebar
        activePage={activePage}
        onNavigate={setActivePage}
        isOpen={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
      />

      <div className="app-main">
        <Topbar
          title={currentPage.label}
          theme={theme}
          onToggleTheme={toggleTheme}
          onOpenSidebar={() => setSidebarOpen(true)}
        />

        <main className="main-content">
          {activePage === "workspace" ? (
            <Workspace />
          ) : activePage === "analyze" ? (
            <Analyze />
          ) : activePage === "anomaly" ? (
            <Anomaly />
          ) : activePage === "reports" ? (
            <Reports />
          ) : activePage === "documents" ? (
            <Documents />
          ) : (
            <PagePlaceholder page={currentPage} />
          )}
        </main>
      </div>
    </div>
  );
}
