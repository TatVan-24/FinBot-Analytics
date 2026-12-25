# Financial Analysis Platform — Frontend Architecture Document

**Phiên bản**: v1.0  
**Ngày**: 07/12/2026  
**Trạng thái**: MVP Local Development  
**Tác giả**: Tài liệu tổng hợp từ quá trình phát triển

---

## 1. Tổng quan

### 1.1. Mục đích tài liệu

Tài liệu này mô tả kiến trúc frontend của **Financial Analysis Platform** — một nền tảng nghiên cứu tài chính thông minh với Agent AI làm trung tâm điều phối. Frontend được xây dựng theo hướng **component-based**, **design-system-driven** và **API-first**, đảm bảo khả năng mở rộng và bảo trì.

### 1.2. Mental Model

Frontend được thiết kế theo ẩn dụ **"ngôi nhà với các gian phòng"**:

- **App Shell** (Sidebar + Topbar): Khung ứng dụng, điều hướng giữa các phòng.
- **Các Page** (Workspace, Analyze, Anomaly, Reports, Documents): Các gian phòng chức năng.
- **Design System**: Ngôn ngữ thiết kế thống nhất (màu sắc, typography, spacing).
- **API Service**: Cầu nối với Backend.
- **Theme Engine**: Light/Dark mode với design tokens.

### 1.3. Nguyên tắc thiết kế

| Nguyên tắc | Mô tả |
|------------|-------|
| **Component-based** | Mỗi UI element là một component độc lập, tái sử dụng được |
| **Design tokens** | Màu sắc, spacing, typography được định nghĩa qua CSS variables |
| **API-first** | Frontend không chứa business logic, chỉ gọi Backend API |
| **Stateless pages** | Pages nhận dữ liệu từ API, không tự quản lý state phức tạp |
| **Responsive-first** | Mobile-first, sidebar chuyển thành drawer trên màn hình nhỏ |
| **Accessibility** | ARIA labels, keyboard navigation, focus states |

---

## 2. Tech Stack

### 2.1. Core Technologies

| Công nghệ | Phiên bản | Mục đích |
|-----------|-----------|----------|
| **React** | 19.3.1 | UI framework |
| **Vite** | 8.4.0 | Build tool & dev server |
| **JavaScript (ES Modules)** | — | Ngôn ngữ chính |
| **ESLint** | 10.15.0 | Code quality & consistency |
| **CSS (Custom Properties)** | — | Styling với design tokens |

### 2.2. Không sử dụng (by design)

| Công nghệ | Lý do |
|-----------|-------|
| TypeScript | MVP phase, ưu tiên tốc độ phát triển |
| Redux/Zustand | State management chưa cần thiết ở MVP |
| UI libraries (MUI, AntD) | Tự xây design system để kiểm soát hoàn toàn |
| CSS-in-JS | Dùng CSS thuần với custom properties |
| React Router | MVP dùng state-based navigation |

---

## 3. Cấu trúc thư mục

```
src/frontend/
├── public/
│   ├── favicon.svg
│   └── icons.svg
│
├── src/
│   ├── assets/
│   │   ├── hero.png
│   │   ├── react.svg
│   │   └── vite.svg
│   │
│   ├── components/
│   │   └── BackendStatus.jsx          # Trạng thái kết nối Backend
│   │
│   ├── pages/
│   │   ├── Workspace/
│   │   │   ├── Workspace.jsx          # Dashboard tổng quan
│   │   │   ├── Workspace.css
│   │   │   ├── MarketTrends.jsx       # Biểu đồ xu hướng
│   │   │   ├── MarketTrends.css
│   │   │   ├── Watchlist.jsx          # Danh sách theo dõi
│   │   │   ├── Watchlist.css
│   │   │   ├── MarketNews.jsx         # Tin tức thị trường
│   │   │   └── MarketNews.css
│   │   │
│   │   ├── Analyze/
│   │   │   ├── Analyze.jsx            # Chat với Agent
│   │   │   └── Analyze.css
│   │   │
│   │   ├── Anomaly/
│   │   │   ├── Anomaly.jsx            # Phát hiện bất thường
│   │   │   └── Anomaly.css
│   │   │
│   │   ├── Reports/
│   │   │   ├── Reports.jsx            # Quản lý báo cáo
│   │   │   └── Reports.css
│   │   │
│   │   └── Documents/
│   │       ├── Documents.jsx          # Quản lý tài liệu
│   │       └── Documents.css
│   │
│   ├── services/
│   │   └── api.js                     # API client
│   │
│   ├── App.jsx                        # Root component
│   ├── App.css                        # App Shell styles
│   ├── main.jsx                       # Entry point
│   └── index.css                      # Design tokens & global styles
│
├── .env.development                   # Environment variables
├── .env.production
├── eslint.config.js
├── index.html
├── package.json
├── package-lock.json
├── vite.config.js
└── README.md
```

### 3.1. Quy ước đặt tên

| Loại | Quy ước | Ví dụ |
|------|---------|-------|
| **Component** | PascalCase | `Workspace.jsx`, `MarketTrends.jsx` |
| **CSS file** | Cùng tên component | `Workspace.css` |
| **Service** | camelCase | `api.js` |
| **Function** | camelCase | `getGoldMarket()`, `formatPrice()` |
| **CSS class** | kebab-case | `.market-card`, `.workspace-page` |
| **CSS variable** | kebab-case | `--text-primary`, `--accent` |

---

## 4. Design System

### 4.1. Design Tokens

Design tokens được định nghĩa trong `src/index.css` dưới dạng CSS custom properties:

```css
:root {
  /* Color scheme */
  color-scheme: light;
  
  /* Background */
  --canvas: #ffffff;
  --surface: #f4f6f9;
  --surface-elevated: #ffffff;
  --surface-hover: #edf2f7;
  
  /* Border */
  --border: #e2e8f0;
  
  /* Text */
  --text-primary: #111827;
  --text-secondary: #64748b;
  --text-muted: #94a3b8;
  
  /* Accent (Slate + Cyan) */
  --accent: #0284c7;
  --accent-hover: #0369a1;
  --accent-soft: #e0f2fe;
  
  /* Financial status */
  --positive: #16a34a;      /* Tăng giá, lợi nhuận */
  --negative: #dc2626;      /* Giảm giá, thua lỗ */
  --warning: #d97706;       /* Cảnh báo */
  --info: #0284c7;          /* Thông tin */
  
  /* Layout */
  --sidebar-width: 260px;
  --topbar-height: 68px;
  
  /* Radius */
  --radius-sm: 6px;
  --radius-md: 10px;
  --radius-lg: 14px;
  
  /* Shadow */
  --shadow-sm: 0 1px 2px rgb(15 23 42 / 5%);
}

/* Dark mode */
:root[data-theme="dark"] {
  color-scheme: dark;
  
  --canvas: #000000;
  --surface: #161b22;
  --surface-elevated: #1c2128;
  --surface-hover: #252c35;
  --border: #30363d;
  
  --text-primary: #e6edf3;
  --text-secondary: #9da7b3;
  --text-muted: #768390;
  
  --accent: #22d3ee;
  --accent-hover: #67e8f9;
  --accent-soft: #083344;
  
  --positive: #4ade80;
  --negative: #f87171;
  --warning: #fbbf24;
  --info: #38bdf8;
  
  --shadow-sm: 0 1px 2px rgb(0 0 0 / 25%);
}
```

### 4.2. Typography

```css
body {
  font-family: Inter, system-ui, -apple-system, BlinkMacSystemFont, 
               "Segoe UI", sans-serif;
  font-size: 14px;
  line-height: 1.5;
}
```

### 4.3. Color Palette

| Token | Light Mode | Dark Mode | Sử dụng |
|-------|------------|-----------|---------|
| `--canvas` | `#ffffff` | `#000000` | Nền chính |
| `--surface` | `#f4f6f9` | `#161b22` | Nền secondary |
| `--accent` | `#0284c7` | `#22d3ee` | Màu chủ đạo (Cyan) |
| `--positive` | `#16a34a` | `#4ade80` | Trạng thái tăng |
| `--negative` | `#dc2626` | `#f87171` | Trạng thái giảm |

### 4.4. Spacing Scale

```css
/* Sử dụng multiples of 4px */
padding: 4px;   /* xs */
padding: 8px;   /* sm */
padding: 12px;  /* md */
padding: 16px;  /* lg */
padding: 24px;  /* xl */
padding: 32px;  /* 2xl */
```

---

## 5. App Shell

### 5.1. Cấu trúc tổng thể

```
┌─────────────────────────────────────────────────────────┐
│                      App Shell                          │
│  ┌──────────┐  ┌─────────────────────────────────────┐ │
│  │          │  │           Topbar                    │ │
│  │ Sidebar  │  │  ┌─────────┐  ┌──────────────────┐ │ │
│  │          │  │  │Breadcrumb│  │ Theme Toggle     │ │ │
│  │ ┌──────┐ │  │  └─────────┘  └──────────────────┘ │ │
│  │ │Brand │ │  ├─────────────────────────────────────┤ │
│  │ └──────┘ │  │                                     │ │
│  │          │  │         Main Content                │ │
│  │ ┌──────┐ │  │                                     │ │
│  │ │ Nav  │ │  │   ┌─────────────────────────────┐   │ │
│  │ │Items │ │  │   │                             │   │ │
│  │ └──────┘ │  │   │      Page Content           │   │ │
│  │          │  │   │   (Workspace/Analyze/...)   │   │ │
│  │ ┌──────┐ │  │   │                             │   │ │
│  │ │Status│ │  │   └─────────────────────────────┘   │ │
│  │ └──────┘ │  │                                     │ │
│  │          │  │                                     │ │
│  │ ┌──────┐ │  │                                     │ │
│  │ │ User │ │  │                                     │ │
│  │ └──────┘ │  │                                     │ │
│  └──────────┘  └─────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────┘
```

### 5.2. Sidebar

**Vị trí**: `src/App.jsx` → `Sidebar` component

**Chức năng**:
- Điều hướng giữa 5 module chính
- Hiển thị trạng thái platform
- Hiển thị thông tin user (Guest/Authenticated)
- Responsive: chuyển thành drawer trên mobile

**Navigation items**:
```javascript
const NAV_ITEMS = [
  { id: "workspace", label: "Workspace", icon: "grid" },
  { id: "analyze", label: "Analyze", icon: "message" },
  { id: "anomaly", label: "Anomaly Detection", icon: "activity" },
  { id: "reports", label: "Reports", icon: "file" },
  { id: "documents", label: "Documents", icon: "folder" },
];
```

**Key features**:
- Active state highlighting
- Icon + label layout
- Smooth transitions
- Keyboard accessible

### 5.3. Topbar

**Vị trí**: `src/App.jsx` → `Topbar` component

**Chức năng**:
- Hiển thị breadcrumb navigation
- Theme toggle (Light/Dark)
- Environment indicator (LOCAL/DEV/PROD)
- Backend status indicator

**Layout**:
```
┌──────────────────────────────────────────────────────┐
│ [☰] Platform / Workspace          LOCAL  [🌙/☀️]    │
└──────────────────────────────────────────────────────┘
```

### 5.4. Theme Management

**State location**: `App.jsx` root component

**Persistence**: `localStorage` với key `financial-analysis-theme`

**Implementation**:
```javascript
const [theme, setTheme] = useState(() => {
  return localStorage.getItem("financial-analysis-theme") || "light";
});

useEffect(() => {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem("financial-analysis-theme", theme);
}, [theme]);
```

**Toggle mechanism**:
```javascript
function toggleTheme() {
  setTheme((current) => (current === "light" ? "dark" : "light"));
}
```

---

## 6. Pages & Modules

### 6.1. Workspace — Financial Dashboard

**Mục đích**: Hiển thị tổng quan thị trường tài chính

**Cấu trúc**:
```
Workspace/
├── Workspace.jsx          # Main page
├── MarketTrends.jsx       # Biểu đồ xu hướng
├── Watchlist.jsx          # Danh sách theo dõi
└── MarketNews.jsx         # Tin tức thị trường
```

**Layout**:
```
┌─────────────────────────────────────────────────────┐
│ FINANCIAL OVERVIEW                                  │
│ Market Overview                                     │
│ Monitor financial markets...          [Status]      │
├─────────────────────────────────────────────────────┤
│ 🔴 HOT NEWS                                         │
│ [Carousel với navigation buttons]                   │
├─────────────────────────────────────────────────────┤
│ MARKETS                                             │
│ ┌──────────┐  ┌──────────┐  ┌──────────┐          │
│ │   Gold   │  │  Stocks  │  │  Crypto  │          │
│ │  $2,650  │  │  6,100   │  │ $95,000  │          │
│ │  +0.47%  │  │  +0.41%  │  │  +1.33%  │          │
│ └──────────┘  └──────────┘  └──────────┘          │
├─────────────────────────────────────────────────────┤
│ MARKET TRENDS                                       │
│ [Asset tabs: Gold | Stocks | Crypto]               │
│ [Range tabs: 1D | 1W | 1M | 3M | 6M | 1Y | ALL]  │
│ ┌─────────────────────────────────────────────────┐│
│ │         [SVG Chart with gradient fill]          ││
│ └─────────────────────────────────────────────────┘│
├─────────────────────────────────────────────────────┤
│ ┌─────────────────────┐  ┌─────────────────────┐   │
│ │    WATCHLIST        │  │   MARKET NEWS       │   │
│ │  [Search + Filter]  │  │  [Search + Filter]  │   │
│ │  [Table of assets]  │  │  [News cards]       │   │
│ └─────────────────────┘  └─────────────────────┘   │
└─────────────────────────────────────────────────────┘
```

**Data flow**:
```
Workspace.jsx
    │
    ├── useEffect() → Load market data
    │       │
    │       ├── getGoldMarket()
    │       ├── getStockIndices()
    │       └── getCryptoMarkets()
    │
    ├── MarketTrends.jsx
    │       │
    │       └── useEffect() → Load historical data
    │               │
    │               └── getGoldHistory(range)
    │
    ├── Watchlist.jsx
    │       │
    │       └── useEffect() → Load quotes for each asset
    │               │
    │               ├── getGoldMarket()
    │               ├── getStock(symbol)
    │               └── getCrypto(symbol)
    │
    └── MarketNews.jsx
            │
            └── useEffect() → Load news
                    │
                    └── getMarketNews({search, category, page})
```

**Key features**:
- Parallel API calls với `Promise.allSettled()`
- Loading states cho từng section
- Error handling riêng cho từng API
- SVG chart rendering (không dùng chart library)
- Responsive grid layout

### 6.2. Analyze — Financial Research Agent

**Mục đích**: Chat với Agent để phân tích tài chính

**Layout**:
```
┌─────────────────────────────────────────────────────┐
│ Financial Research Agent              [Local UI]    │
├─────────────────────────────────────────────────────┤
│                                                     │
│         ┌─────────────────────────────┐            │
│         │                             │            │
│         │    Welcome Screen           │            │
│         │    or                       │            │
│         │    Message History          │            │
│         │                             │            │
│         │  [User message - right]     │            │
│         │  [Agent message - left]     │            │
│         │                             │            │
│         └─────────────────────────────┘            │
│                                                     │
├─────────────────────────────────────────────────────┤
│ ┌─────────────────────────────────────────────────┐│
│ │ [📎 Attach] [🌐 Web Search]                     ││
│ │                                                 ││
│ │ Ask anything about financial markets...         ││
│ │                                                 ││
│ │                                    [↑ Send]     ││
│ └─────────────────────────────────────────────────┘│
│ AI-generated analysis may contain errors...        │
└─────────────────────────────────────────────────────┘
```

**State management**:
```javascript
const [messages, setMessages] = useState([]);
const [prompt, setPrompt] = useState("");
const [webSearch, setWebSearch] = useState(false);
const [selectedFile, setSelectedFile] = useState(null);
const [artifact, setArtifact] = useState(null);
```

**Key features**:
- Message history với scroll auto
- File attachment (PDF, TXT, MD, CSV)
- Web search toggle
- Suggestion prompts
- Artifact panel (khi Agent tạo report/note)
- Markdown rendering (planned)
- Streaming response (planned)

### 6.3. Anomaly Detection

**Mục đích**: Upload CSV và phát hiện bất thường

**Layout**:
```
┌─────────────────────────────────────────────────────┐
│ MACHINE LEARNING                                    │
│ Anomaly Detection                                   │
│ Upload a dataset to identify unusual patterns...    │
├─────────────────────────────────────────────────────┤
│                                                     │
│  [1] Upload CSV  ───  [2] Preview  ───  [3] Run    │
│                                                     │
│  ┌───────────────────────────────────────────────┐ │
│  │                                               │ │
│  │  Upload your dataset                          │ │
│  │                                               │ │
│  │  ┌─────────────────────────────────────────┐  │ │
│  │  │                                         │  │ │
│  │  │    [Upload Icon]                        │  │ │
│  │  │    Click to upload your CSV             │  │ │
│  │  │    CSV files only · Max 20 MB           │  │ │
│  │  │    [Browse files]                       │  │ │
│  │  │                                         │  │ │
│  │  └─────────────────────────────────────────┘  │ │
│  │                                               │ │
│  │  Dataset requirements:                        │ │
│  │  First row: column names                      │ │
│  │  Subsequent rows: data records                │ │
│  │                                               │ │
│  └───────────────────────────────────────────────┘ │
│                                                     │
└─────────────────────────────────────────────────────┘
```

**Workflow**:
```
Upload CSV
    ↓
Validate (extension, size, format)
    ↓
Parse CSV (frontend)
    ↓
Preview data (5 rows)
    ↓
User confirms
    ↓
Call Anomaly API (planned)
    ↓
Display results
```

**State management**:
```javascript
const [stage, setStage] = useState("upload"); // upload | preview | confirmed
const [file, setFile] = useState(null);
const [headers, setHeaders] = useState([]);
const [previewRows, setPreviewRows] = useState([]);
const [totalRows, setTotalRows] = useState(0);
```

**Key features**:
- Client-side CSV parsing
- Step-by-step wizard
- Data preview table
- File validation (type, size, format)
- Progress indicator

### 6.4. Reports

**Mục đích**: Quản lý báo cáo và ghi chú HTML

**Layout**:
```
┌─────────────────────────────────────────────────────┐
│ Reports                              [Backend ✓]   │
├─────────────────────────────────────────────────────┤
│ ┌─────────────────────────────────┐  ┌───────────┐ │
│ │                                 │  │           │ │
│ │ [🔍 Search...] [Category ▼]    │  │  Report   │ │
│ │ [Status ▼]                      │  │ Assistant │ │
│ │                                 │  │           │ │
│ │ YOUR REPORTS                    │  │ [🤖 Bot]  │ │
│ │ 12 reports found                │  │           │ │
│ │                                 │  │ What would│ │
│ │ ┌─────────────────────────────┐│  │ you like  │ │
│ │ │ 📄 Gold Market Analysis     ││  │ to do?    │ │
│ │ │    Market Research          ││  │           │ │
│ │ │    Analysis of gold market  ││  │ [Suggest] │ │
│ │ │    trends...                ││  │ [Suggest] │ │
│ │ │    RPT-001 · 2026-12-01     ││  │           │ │
│ │ │    [👁] [⬇] [🗑]            ││  │           │ │
│ │ └─────────────────────────────┘│  │           │ │
│ │                                 │  │ [Chat...] │ │
│ │ ┌─────────────────────────────┐│  │    [↑]    │ │
│ │ │ 📄 Apple Financial Research ││  │           │ │
│ │ │    Company Research         ││  │           │ │
│ │ │    ...                      ││  │           │ │
│ │ └─────────────────────────────┘│  │           │ │
│ │                                 │  │           │ │
│ └─────────────────────────────────┘  └───────────┘ │
└─────────────────────────────────────────────────────┘
```

**Features**:
- Search by title/ID
- Filter by category
- Filter by status (Draft/Completed)
- Preview HTML in modal
- Download as HTML file
- Delete report
- Agent chat panel (planned)

**API integration**:
```javascript
// Load reports
const result = await getReports({
  search,
  category,
  status,
});

// Delete report
await deleteReportApi(reportId);

// Download
const blob = new Blob([report.html], { type: "text/html" });
const url = URL.createObjectURL(blob);
```

### 6.5. Documents

**Mục đích**: Quản lý tài liệu đã upload

**Layout**:
```
┌─────────────────────────────────────────────────────┐
│ Documents                            [Backend ✓]   │
├─────────────────────────────────────────────────────┤
│ ┌─────────────────────────────────┐  ┌───────────┐ │
│ │                                 │  │           │ │
│ │ Total: 42  Ready: 38  Proc: 4  │  │ Document  │ │
│ │                                 │  │ Assistant │ │
│ │ [🔍 Search...] [Type ▼]        │  │           │ │
│ │ [Status ▼] [📤 Upload]         │  │ [🤖 Bot]  │ │
│ │                                 │  │           │ │
│ │ ┌─────────────────────────────┐│  │ What do   │ │
│ │ │ Name        │ Type │ Size  ││  │ you need? │ │
│ │ ├─────────────┼──────┼───────┤│  │           │ │
│ │ │ 📄 report.pdf│ PDF │ 2.4MB ││  │ [Suggest] │ │
│ │ │   DOC-001   │      │ Ready ││  │ [Suggest] │ │
│ │ │             │      │ 12/01 ││  │           │ │
│ │ │        [👁] [🗑]            ││  │           │ │
│ │ ├─────────────┼──────┼───────┤│  │           │ │
│ │ │ 📄 data.csv │ CSV │ 128KB ││  │           │ │
│ │ │   DOC-002   │      │ Ready ││  │           │ │
│ │ │             │      │ 11/30 ││  │           │ │
│ │ │        [👁] [🗑]            ││  │ [Chat...] │ │
│ │ └─────────────┴──────┴───────┘│  │    [↑]    │ │
│ │                                 │  │           │ │
│ └─────────────────────────────────┘  └───────────┘ │
└─────────────────────────────────────────────────────┘
```

**Features**:
- Upload files (PDF, TXT, MD, CSV)
- Search by filename/ID
- Filter by file type
- Filter by status (Uploaded/Processing/Ready/Failed)
- View document details
- Delete document
- Agent chat panel (planned)

**API integration**:
```javascript
// Upload
const formData = new FormData();
formData.append("file", file);
const document = await uploadDocument(file);

// List
const response = await getDocuments({
  search,
  fileExtension,
  status,
});

// Delete
await deleteDocumentApi(documentId);
```

---

## 7. API Service Layer

### 7.1. API Client

**Vị trí**: `src/services/api.js`

**Cấu hình**:
```javascript
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ||
  "http://127.0.0.1:8000/api/v1";
```

**Core function**:
```javascript
async function requestJson(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, options);
  
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      message = body.error?.message || message;
    } catch {
      // Keep HTTP error message
    }
    throw new Error(message);
  }
  
  return response.json();
}
```

### 7.2. API Endpoints

#### Market Data APIs

```javascript
// Gold
export function getGoldMarket() {
  return requestJson("/market/gold");
}

export function getGoldHistory(range) {
  return requestJson(`/market/gold/history?range=${range}`);
}

// Stocks
export function getStockIndices() {
  return requestJson("/market/stocks/indices");
}

export function getStock(symbol) {
  return requestJson(`/market/stocks/${encodeURIComponent(symbol)}`);
}

export function getStockHistory(symbol, range) {
  return requestJson(
    `/market/stocks/${encodeURIComponent(symbol)}/history?range=${range}`
  );
}

// Crypto
export function getCryptoMarkets() {
  return requestJson("/market/crypto");
}

export function getCrypto(symbol) {
  return requestJson(`/market/crypto/${encodeURIComponent(symbol)}`);
}

export function getCryptoHistory(symbol, range) {
  return requestJson(
    `/market/crypto/${encodeURIComponent(symbol)}/history?range=${range}`
  );
}

// News
export function getMarketNews({
  search = "",
  category = "",
  page = 1,
  pageSize = 10,
} = {}) {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  
  if (search.trim()) params.set("search", search.trim());
  if (category) params.set("category", category);
  
  return requestJson(`/market/news?${params.toString()}`);
}

export function getHotNews(limit = 5) {
  return requestJson(`/market/news/hot?limit=${limit}`);
}
```

#### Documents APIs

```javascript
export function getDocuments({
  search = "",
  fileExtension = "",
  status = "",
} = {}) {
  const params = new URLSearchParams();
  
  if (search.trim()) params.set("search", search.trim());
  if (fileExtension) params.set("file_extension", fileExtension);
  if (status) params.set("status", status);
  
  const query = params.toString();
  return requestJson(`/documents${query ? `?${query}` : ""}`);
}

export function getDocument(documentId) {
  return requestJson(`/documents/${encodeURIComponent(documentId)}`);
}

export function uploadDocument(file) {
  const formData = new FormData();
  formData.append("file", file);
  
  return requestJson("/documents", {
    method: "POST",
    body: formData,
  });
}

export function deleteDocument(documentId) {
  return requestJson(
    `/documents/${encodeURIComponent(documentId)}`,
    { method: "DELETE" }
  );
}
```

#### Reports APIs

```javascript
export function getReports({
  search = "",
  category = "",
  status = "",
} = {}) {
  const params = new URLSearchParams();
  
  if (search.trim()) params.set("search", search.trim());
  if (category && category !== "All categories") {
    params.set("category", category);
  }
  if (status && status !== "All statuses") {
    params.set("status", status.toLowerCase());
  }
  
  const query = params.toString();
  return requestJson(`/reports${query ? `?${query}` : ""}`);
}

export function deleteReport(reportId) {
  return requestJson(
    `/reports/${encodeURIComponent(reportId)}`,
    { method: "DELETE" }
  );
}
```

#### Health Check

```javascript
export function checkBackendHealth() {
  return requestJson("/health");
}
```

### 7.3. Error Handling

**Strategy**:
- API errors được throw dưới dạng `Error` objects
- Components catch errors và hiển thị UI states
- Không có global error boundary (MVP phase)

**Example**:
```javascript
useEffect(() => {
  async function loadReports() {
    setIsLoading(true);
    setLoadError("");
    
    try {
      const result = await getReports({ search, category, status });
      setReports(result.items.map(normalizeReport));
    } catch (error) {
      setLoadError(error.message);
    } finally {
      setIsLoading(false);
    }
  }
  
  loadReports();
}, [search, category, status]);
```

---

## 8. State Management

### 8.1. Current Approach

**Strategy**: Component-level state với `useState` và `useEffect`

**Rationale**:
- MVP phase, chưa cần global state
- Mỗi page tự quản lý state của mình
- Data fetching trong `useEffect`
- No Redux/Zustand overhead

### 8.2. State Locations

| State | Location | Scope |
|-------|----------|-------|
| Theme | `App.jsx` | Global |
| Active page | `App.jsx` | Global |
| Sidebar open | `App.jsx` | Global |
| Market data | `Workspace.jsx` | Page |
| Messages | `Analyze.jsx` | Page |
| Reports list | `Reports.jsx` | Page |
| Documents list | `Documents.jsx` | Page |

### 8.3. Data Fetching Pattern

```javascript
useEffect(() => {
  let active = true;
  
  async function loadData() {
    setIsLoading(true);
    setError("");
    
    try {
      const data = await apiCall();
      if (active) {
        setData(data);
      }
    } catch (error) {
      if (active) {
        setError(error.message);
      }
    } finally {
      if (active) {
        setIsLoading(false);
      }
    }
  }
  
  loadData();
  
  return () => {
    active = false; // Cleanup để tránh memory leak
  };
}, [dependencies]);
```

### 8.4. Future Considerations

Khi application phát triển, có thể cần:
- **Context API**: Cho theme, user authentication
- **React Query/SWR**: Cho data fetching với caching
- **Zustand**: Nếu cần global state phức tạp hơn

---

## 9. Routing & Navigation

### 9.1. Current Approach

**Strategy**: State-based navigation, không dùng React Router

**Implementation**:
```javascript
// App.jsx
const [activePage, setActivePage] = useState("workspace");

// Render
{activePage === "workspace" && <Workspace />}
{activePage === "analyze" && <Analyze />}
{activePage === "anomaly" && <Anomaly />}
{activePage === "reports" && <Reports />}
{activePage === "documents" && <Documents />}
```

**Rationale**:
- MVP phase, chưa cần deep linking
- Simpler implementation
- Faster page transitions (no route matching)
- State preserved khi chuyển page

### 9.2. Navigation Flow

```
User clicks nav item
    ↓
setActivePage(pageId)
    ↓
Re-render App component
    ↓
Render corresponding page component
    ↓
Page component mounts
    ↓
useEffect() triggers data fetching
    ↓
Display loading state
    ↓
Data loaded → Display content
```

### 9.3. Future Migration

Khi cần:
- Deep linking (shareable URLs)
- Browser back/forward
- Route parameters

→ Migrate to React Router:
```javascript
import { BrowserRouter, Routes, Route } from "react-router-dom";

<BrowserRouter>
  <Routes>
    <Route path="/" element={<Workspace />} />
    <Route path="/analyze" element={<Analyze />} />
    <Route path="/anomaly" element={<Anomaly />} />
    <Route path="/reports" element={<Reports />} />
    <Route path="/documents" element={<Documents />} />
  </Routes>
</BrowserRouter>
```

---

## 10. Styling Approach

### 10.1. CSS Architecture

**Structure**:
```
index.css          → Design tokens + global styles
App.css            → App Shell styles
Workspace.css      → Workspace page styles
Analyze.css        → Analyze page styles
...
```

**Principles**:
- **CSS Custom Properties**: Design tokens
- **BEM-like naming**: `.block__element--modifier`
- **Component-scoped**: Mỗi component có CSS file riêng
- **No CSS-in-JS**: Dùng CSS thuần

### 10.2. Responsive Design

**Breakpoints**:
```css
/* Mobile first */
@media (max-width: 760px) {
  /* Tablet */
}

@media (max-width: 640px) {
  /* Mobile */
}

@media (max-width: 420px) {
  /* Small mobile */
}
```

**Key responsive features**:
- Sidebar → Drawer on mobile
- Grid layouts → Single column
- Font sizes scale down
- Padding reduces

### 10.3. Common Patterns

**Card component**:
```css
.card {
  padding: 20px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--surface-elevated);
  box-shadow: var(--shadow-sm);
}

.card:hover {
  border-color: var(--accent);
}
```

**Button component**:
```css
.button {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  border: 1px solid var(--accent);
  border-radius: var(--radius-md);
  background: var(--accent);
  color: white;
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background 150ms ease;
}

.button:hover {
  background: var(--accent-hover);
}

.button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
```

**Input component**:
```css
.input {
  height: 38px;
  padding: 0 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface-elevated);
  color: var(--text-primary);
  font: inherit;
  font-size: 12px;
}

.input:focus {
  outline: none;
  border-color: var(--accent);
}
```

---

## 11. Build & Development

### 11.1. Development Server

**Command**:
```bash
cd src/frontend
npm run dev
```

**Features**:
- Hot Module Replacement (HMR)
- Fast refresh
- Source maps
- Default port: `5173`

### 11.2. Build

**Command**:
```bash
npm run build
```

**Output**:
```
dist/
├── index.html
├── assets/
│   ├── index-[hash].js
│   ├── index-[hash].css
│   └── [other assets]
```

**Features**:
- Minification
- Code splitting
- Asset hashing
- Tree shaking

### 11.3. Linting

**Command**:
```bash
npm run lint
```

**Configuration**: `eslint.config.js`

**Rules**:
- React hooks rules
- React refresh compatibility
- ES6+ best practices

### 11.4. Environment Variables

**Files**:
- `.env.development` — Local development
- `.env.production` — Production build

**Variables**:
```bash
VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
```

**Usage**:
```javascript
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL;
```

---

## 12. Integration với Backend

### 12.1. API Contract

**Base URL**: `http://127.0.0.1:8000/api/v1`

**Authentication**: Chưa implement (MVP phase)

**Response format**:
```json
{
  "data": { ... },
  "error": null
}
```

**Error format**:
```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Error description",
    "details": null
  }
}
```

### 12.2. CORS Configuration

**Backend** (`app.py`):
```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

### 12.3. Data Flow

```
User Action
    ↓
Component Event Handler
    ↓
API Service Call
    ↓
Fetch Request → Backend
    ↓
Response → Component
    ↓
State Update
    ↓
Re-render
```

### 12.4. Backend Status Monitoring

**Component**: `BackendStatus.jsx`

**Functionality**:
- Ping `/health` endpoint mỗi 30 giây
- Display connection status
- Visual indicator (green/red dot)

**Implementation**:
```javascript
useEffect(() => {
  const check = async () => {
    try {
      await checkBackendHealth();
      setStatus("online");
    } catch {
      setStatus("offline");
    }
  };
  
  check();
  const interval = setInterval(check, 30000);
  
  return () => clearInterval(interval);
}, []);
```

---

## 13. Performance Optimization

### 13.1. Current Optimizations

**Code splitting**: Vite tự động split code theo route

**Lazy loading**: Chưa implement (MVP phase)

**Image optimization**:
- SVG icons (scalable, small size)
- Placeholder images

**API calls**:
- Parallel fetching với `Promise.allSettled()`
- Debounced search (planned)
- Pagination cho large lists

### 13.2. Bundle Analysis

**Command**:
```bash
npm run build
```

**Output size** (ước tính):
- JS: ~150KB gzipped
- CSS: ~20KB gzipped
- Total: ~170KB gzipped

### 13.3. Future Optimizations

- **React.lazy()**: Lazy load page components
- **Virtualization**: Cho large lists (Watchlist, Documents)
- **Service Worker**: Offline support, caching
- **Image lazy loading**: `loading="lazy"` attribute
- **Memoization**: `React.memo()`, `useMemo()`, `useCallback()`

---

## 14. Accessibility

### 14.1. ARIA Labels

**Example**:
```javascript
<button
  onClick={onToggleTheme}
  aria-label={`Switch to ${theme === "light" ? "dark" : "light"} mode`}
  title={`Switch to ${theme === "light" ? "dark" : "light"} mode`}
>
  <Icon name={theme === "light" ? "moon" : "sun"} />
</button>
```

### 14.2. Keyboard Navigation

**Focus states**:
```css
button:focus-visible,
a:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
```

**Tab order**: Logical order theo DOM structure

### 14.3. Semantic HTML

**Example**:
```html
<nav aria-label="Main navigation">
  <button>Workspace</button>
  <button>Analyze</button>
</nav>

<main>
  <section>
    <h1>Market Overview</h1>
    ...
  </section>
</main>
```

---

## 15. Testing Strategy

### 15.1. Current Status

**Unit tests**: Chưa implement

**E2E tests**: Chưa implement

**Manual testing**: Đang thực hiện

### 15.2. Recommended Testing Stack

**Unit/Integration**:
- **Vitest**: Fast, Vite-native
- **React Testing Library**: Component testing

**E2E**:
- **Playwright**: Cross-browser, reliable

**Visual regression**:
- **Chromatic**: Storybook integration

### 15.3. Test Coverage Goals

| Type | Target |
|------|--------|
| Components | 80% |
| Services | 90% |
| Utils | 100% |
| E2E flows | Critical paths |

---

## 16. Deployment

### 16.1. Current Deployment

**Local development**:
```bash
npm run dev
```

**Production build**:
```bash
npm run build
# Output: dist/
```

### 16.2. Future Deployment Options

**Static hosting**:
- Vercel
- Netlify
- AWS S3 + CloudFront

**Docker**:
```dockerfile
FROM node:20-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
```

---

## 17. Known Limitations & Future Work

### 17.1. Current Limitations

| Limitation | Impact | Priority |
|------------|--------|----------|
| No authentication | All features accessible | High |
| No real-time updates | Manual refresh needed | Medium |
| No error boundaries | App crashes on errors | Medium |
| No offline support | Requires internet | Low |
| No i18n | English only | Low |

### 17.2. Roadmap

**Phase 2**:
- [ ] Authentication flow (Cognito integration)
- [ ] Agent Runtime integration
- [ ] Real-time updates (WebSocket/SSE)
- [ ] Error boundaries
- [ ] Loading skeletons

**Phase 3**:
- [ ] PWA support
- [ ] Offline mode
- [ ] Internationalization
- [ ] Advanced analytics
- [ ] Performance monitoring

**Phase 4**:
- [ ] Micro-frontend architecture
- [ ] Design system documentation
- [ ] Component library
- [ ] Automated testing suite

---

## 18. Conclusion

Frontend của Financial Analysis Platform được xây dựng với:

✅ **Modern stack**: React 19 + Vite 8  
✅ **Design system**: Consistent tokens throughout  
✅ **Component architecture**: Modular, reusable  
✅ **API-first**: Clean separation of concerns  
✅ **Responsive design**: Mobile-first approach  
✅ **Accessibility**: ARIA labels, keyboard navigation  
✅ **Performance**: Optimized bundle, lazy loading ready  

**Next steps**:
1. Integrate Agent Runtime
2. Implement authentication
3. Add real-time updates
4. Enhance error handling
5. Build comprehensive test suite

---