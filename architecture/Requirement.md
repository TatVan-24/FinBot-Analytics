# Financial Analysis Platform — Requirements Document

**Phiên bản**: v1.0  
**Ngày**: 07/12/2026  
**Trạng thái**: MVP Local Development  
**Tác giả**: Tài liệu tổng hợp từ quá trình phát triển

---

## 1. Tổng quan sản phẩm

### 1.1. Mô tả sản phẩm

Financial Analysis Platform là một nền tảng nghiên cứu tài chính thông minh, tích hợp **Agent AI** làm trung tâm điều phối. Hệ thống cho phép người dùng:

- Theo dõi thị trường tài chính (vàng, chứng khoán, crypto, tin tức).
- Phân tích tài liệu, dữ liệu bằng ngôn ngữ tự nhiên.
- Phát hiện bất thường trong dữ liệu tài chính.
- Tạo và quản lý báo cáo, ghi chú dưới dạng HTML.
- Quản lý nguồn tài liệu tập trung.

### 1.2. Mental Model

Hệ thống được thiết kế theo ẩn dụ **"ngôi nhà với các gian phòng"**:

- **Các sidebar** (Workspace, Analyze, Anomaly, Reports, Documents) là các gian phòng chức năng.
- **Agent Runtime** là mạch điện chạy xuyên suốt, có thể điều phối dữ liệu và hành động giữa các gian phòng.
- **Backend** là hệ thống nước — cung cấp dữ liệu và capability.
- **Documents** là kho dữ liệu dùng chung giữa các module.

### 1.3. Đối tượng sử dụng

| Vai trò | Quyền truy cập |
|---------|----------------|
| **Guest** | Chỉ xem được Workspace (dữ liệu công khai) |
| **Authenticated User** | Truy cập đầy đủ 5 module |

---

## 2. Functional Requirements

### 2.1. FR-01: Workspace — Financial Dashboard

**Phạm vi**: Guest + Authenticated User

**Mục tiêu**: Hiển thị tổng quan thị trường tài chính, thể hiện khả năng thu thập và điều phối dữ liệu của Agent.

#### 2.1.1. Dữ liệu hiển thị

| Khu vực | Nội dung | Nguồn dữ liệu |
|---------|----------|---------------|
| Market Overview | Giá vàng (XAU/USD), S&P 500, Bitcoin | Market Data APIs |
| Market Trends | Biểu đồ biến động giá theo thời gian | Historical APIs |
| Hot News | Tin nổi bật dạng banner carousel | News API |
| Market News | Danh sách tin có tìm kiếm, lọc, phân trang | News API |
| Watchlist | Tài sản theo dõi cá nhân | User data |

#### 2.1.2. Lịch cập nhật

- **Thời gian**: 00:00 UTC mỗi ngày (07:00 Việt Nam).
- **Cơ chế**: GitHub Actions / AWS EventBridge Scheduler → Ingestion Worker → Database → API.
- **Lưu trữ**: Dữ liệu lưu theo ngày tại S3 (khi deploy), SQLite (khi local).

#### 2.1.3. Yêu cầu chức năng

| ID | Yêu cầu | Ưu tiên |
|----|---------|---------|
| FR-01.1 | Hiển thị tổng quan thị trường | P1 |
| FR-01.2 | Hiển thị financial metrics | P1 |
| FR-01.3 | Hiển thị biểu đồ tài chính | P1 |
| FR-01.4 | Hiển thị financial news trong ngày | P1 |
| FR-01.5 | Lấy tin tức từ News API | P1 |
| FR-01.6 | Lưu và cập nhật dữ liệu news | P2 |

---

### 2.2. FR-02: Analyze — Financial Research Agent

**Phạm vi**: Authenticated User only

**Mục tiêu**: Trung tâm điều phối của hệ thống. Agent nhận yêu cầu bằng ngôn ngữ tự nhiên, lập kế hoạch và thực thi thông qua các tools.

#### 2.2.1. Khả năng của Agent

- Phân tích thông tin tài chính.
- Phân tích tài liệu user upload.
- Truy vấn Workspace để tổng hợp dữ liệu thị trường.
- Gọi Anomaly Detection để đánh giá rủi ro.
- Tạo notes và reports HTML.
- Đọc, chỉnh sửa hoặc xóa report theo yêu cầu.
- Quản lý tài liệu theo yêu cầu user.

#### 2.2.2. Kiến trúc Conversation

**Mô hình Single Conversation với Reset Context**:

```
Conversation (duy nhất cho mỗi user)
│
├── Context Segment 01
│   ├── Messages 1–20
│   └── STM 01
│
├── Context Reset (Summary Carryover)
│
├── Context Segment 02
│   ├── Messages 21–35
│   └── STM 02
│
└── Context Segment 03
    ├── Messages 36–...
    └── STM 03
```

**Nguyên tắc**:
- Toàn bộ lịch sử hội thoại được giữ nguyên.
- Reset Context đóng segment cũ, tạo segment mới.
- Summary ngắn từ segment cũ được chuyển tiếp vào STM mới (Summary Carryover).
- Long-term memory (User + Conversation) vẫn được duy trì.

#### 2.2.3. Memory Architecture

| Loại Memory | Phạm vi | Nội dung |
|-------------|---------|----------|
| Short-term Memory (STM) | Context Segment | Recent messages, current topic, working summary |
| Long-term Memory (LTM) | User + Conversation | Preferences, watchlist, decisions, summaries |

**Chính sách reset STM**:
- Theo thời gian không hoạt động.
- Theo số lượng message/token.
- Theo sự kiện Reset Context.
- Theo nhu cầu compact context.

#### 2.2.4. Artifact Workspace

Khi Agent tạo hoặc chỉnh sửa artifact (report/note), giao diện chuyển sang chế độ Artifact Workspace:

| Chat Panel | Artifact Panel |
|------------|----------------|
| Hội thoại Agent | Code / Live Preview |
| User / AI messages | Reports / Diagrams |
| Artifact Card | Version v1/v2 |
| Input Box | Copy / Download |

#### 2.2.5. Yêu cầu chức năng

| ID | Yêu cầu | Ưu tiên |
|----|---------|---------|
| FR-02.1 | Chat với Financial Research Agent | P1 |
| FR-02.2 | Upload PDF, MD, TXT | P1 |
| FR-02.3 | Upload CSV, Excel, Word | P1 |
| FR-02.4 | Parse và trích xuất dữ liệu | P1 |
| FR-02.5 | RAG retrieval trên tài liệu | P1 |
| FR-02.6 | Web/news search thông qua Agent | P1 |
| FR-02.7 | Agent lập kế hoạch và điều phối Tools | P1 |
| FR-02.8 | Trả lời có citations | P1 |
| FR-02.9 | Lưu lịch sử hội thoại | P2 |

---

### 2.3. FR-03: Anomaly Detection

**Phạm vi**: Authenticated User only

**Mục tiêu**: Phát hiện các bất thường trong dữ liệu tài chính. Có hai cách sử dụng:

1. **User trực tiếp** vào sidebar Anomaly Detection.
2. **Agent ở FR-02** gọi Anomaly Detection thông qua tool.

#### 2.3.1. Luồng xử lý

```
Upload CSV
    ↓
Validate & Preview Data
    ↓
User xác nhận dữ liệu
    ↓
Anomaly Model API
    ↓
Prediction + Anomaly Score + Insights
    ↓
Display Results
    ↓
(Optional) Handoff to Analyze
```

**Nguyên tắc quan trọng**: Không tự động predict ngay khi upload. Phải có bước preview và user xác nhận dữ liệu trước khi thực thi.

#### 2.3.2. Yêu cầu chức năng

| ID | Yêu cầu | Ưu tiên |
|----|---------|---------|
| FR-03.1 | Upload báo cáo tài chính | P1 |
| FR-03.2 | Trích xuất financial metrics | P1 |
| FR-03.3 | Gửi dữ liệu đến anomaly model | P1 |
| FR-03.4 | Hiển thị anomaly score | P1 |
| FR-03.5 | Hiển thị các feature bất thường | P1 |
| FR-03.6 | Agent có thể gọi Anomaly API | P1 |
| FR-03.7 | Giải thích kết quả dựa trên evidence | P1 |

---

### 2.4. FR-04: Authentication

**Phạm vi**: Toàn hệ thống

**Mục tiêu**: Xác thực người dùng thông qua AWS Cognito.

#### 2.4.1. Yêu cầu

- Đăng ký bằng AWS Cognito.
- Đăng nhập / đăng xuất.
- Public landing page không yêu cầu authentication.
- Các chức năng yêu cầu dữ liệu cá nhân phải yêu cầu đăng nhập.
- Backend xác minh Cognito JWT.
- Backend lấy user identity từ token, **không tin `user_id` frontend gửi lên**.

---

### 2.5. FR-05: Reports Management

**Phạm vi**: Authenticated User only

**Mục tiêu**: Quản lý các HTML reports và notes do Agent tạo.

#### 2.5.1. Phân biệt Note và Report

| Loại | Mục đích | Đặc điểm |
|------|----------|----------|
| **Note** | Ghi chú kiến thức | Tóm tắt, mind map, định nghĩa ngắn, bố cục linh hoạt |
| **Report** | Báo cáo chính thức | Cấu trúc rõ ràng, formal, có mục lục, căn lề, header/footer |

**Định dạng**: Cả hai đều lưu dưới dạng HTML, khác nhau ở `artifact_type` và template.

#### 2.5.2. Chức năng

- Xem danh sách reports/notes.
- Preview HTML.
- Download HTML.
- Xóa report.
- Yêu cầu Agent chỉnh sửa report bằng ngôn ngữ tự nhiên.
- Lưu lịch sử phiên bản report.

#### 2.5.3. Layout

- Khu vực chính hiển thị report.
- Phía dưới có chat nhỏ theo kiểu ChatGPT.
- Khi user đang mở một report, chat cần hiểu report đó là context hiện tại.

---

### 2.6. FR-06: Documents Management

**Phạm vi**: Authenticated User only

**Mục tiêu**: Quản lý tài liệu đã upload — nguồn dữ liệu dùng chung cho RAG, Agent và Anomaly Detection.

#### 2.6.1. Nguyên tắc kiến trúc

- **Shared Document Storage**: Upload từ Documents hay Analyze đều tạo cùng một Document.
- **Không tạo bản sao riêng** cho từng module.
- **Agent không truy cập DB/filesystem trực tiếp** — gọi capability qua backend.

#### 2.6.2. Chức năng

- Upload tài liệu (PDF, TXT, MD, CSV, Excel, Word).
- Hiển thị metadata: tên, định dạng, kích thước, ngày upload, trạng thái.
- Trạng thái xử lý: `uploaded` → `processing` → `ready` / `failed`.
- Preview nội dung.
- Xóa tài liệu.
- Truy xuất tài liệu và nguồn gốc dữ liệu.

---

## 3. Non-functional Requirements

### 3.1. Data Isolation

| Module | Dữ liệu | Phân quyền |
|--------|---------|------------|
| Workspace | Market data, News | **Public** — tất cả user xem giống nhau |
| Analyze | Conversations, Messages, Context Segments | **Private** — mỗi user chỉ thấy của mình |
| Documents | Uploaded files, metadata | **Private** — mỗi user chỉ thấy của mình |
| Reports | Notes, Reports HTML | **Private** — mỗi user chỉ thấy của mình |
| Anomaly | Uploaded datasets, prediction results | **Private** — mỗi user chỉ thấy của mình |
| Knowledge Space | Chunks, embeddings, indexes | **Private per user** |

**Nguyên tắc**: Mọi truy vấn đến dữ liệu riêng phải được giới hạn bằng `owner_id` lấy từ authentication context ở Backend.

### 3.2. Performance

| Chỉ số | Mục tiêu |
|--------|----------|
| Ingestion time | Dưới 5 phút cho document trung bình |
| API response time | Dưới 500ms cho các endpoint chính |
| Cache TTL (market data) | 60 giây |
| Max Stale Age | 5 phút |
| Embedding batch size | Cấu hình được qua environment |

### 3.3. Reliability

- **Stale-if-error**: Khi provider lỗi, trả dữ liệu cũ nếu còn trong Max Stale Age.
- **Retry policy**: Cấu hình được qua environment.
- **Job state**: Lưu trạng thái ingestion để phục hồi khi lỗi.

### 3.4. Security

- API key không được commit vào Git.
- Cấu hình qua environment variables / AWS Secrets Manager.
- Ownership check ở mọi tầng (API, Service, Repository).
- Không tin `owner_id` từ frontend.

---

## 4. Architecture Decisions

### 4.1. Agent Architecture

```
User
  │
  ▼
Agent Runtime
  │
  ├── LLM Planner (đề xuất plan)
  ├── Plan Validator (kiểm tra hợp lệ)
  ├── DAG Scheduler (điều phối thực thi)
  ├── Task/Step State (quản lý trạng thái)
  └── Harness (kiểm soát execution)
          │
          ▼
    Tool Wrappers
          │
          ├── Knowledge Tools (Documents, RAG, Citations)
          ├── Data Analysis Tools (Profiling, EDA, Statistics)
          ├── ML Tools (Anomaly Detection, Forecasting)
          └── Artifact Tools (Notes, Reports)
```

**Nguyên tắc**:
- Agent Runtime không chứa business logic.
- LLM không tự thực thi tools hoặc tự quyết định task state.
- Backend là nơi enforce ownership và authorization.
- Mọi side-effect phải được kiểm soát bởi Runtime và Harness.

### 4.2. RAG Pipeline

```
Document Upload
      ↓
Parser (CSV / TXT / MD / PDF)
      ↓
ParsedBlock[]
      ↓
Chunker (Structure-aware, Semantic-first)
      ↓
Chunk[]
      ↓
Embedding Provider (NVIDIA NIM → Cloudflare Workers AI)
      ↓
Vector Index
      ↓
Retrieval (Hybrid: Dense + Sparse)
      ↓
Reranking
      ↓
Context + Citations → LLM
```

**Các quyết định đã chốt**:

| Thành phần | Quyết định |
|------------|------------|
| Parser | Tách biệt theo loại file (CSV, TXT/MD, PDF) |
| Chunking | Structure-aware, semantic-first, token fallback |
| Tokenizer | Pluggable `TokenCounter`, default `cl100k_base` |
| Heading | Gắn vào text chunk + lưu `heading_context` |
| Overlap | Semantic unit, reset khi heading mới |
| Embedding | Đang benchmark NVIDIA NIM, hướng tới Cloudflare Workers AI |
| Retrieval | Benchmark Dense, Sparse, Hybrid trước khi chọn |

### 4.3. Ingestion Strategy

| Loại tác vụ | Chiến lược | Ví dụ |
|-------------|------------|-------|
| Nhẹ, nhanh | **Synchronous** | CSV nhỏ < 5MB, validation |
| Nặng, lâu | **Asynchronous** | PDF dài, OCR, embedding, batch prediction |

**Cơ chế**:
- MVP: SQLite job records + FastAPI BackgroundTasks.
- Production: Database-backed job state + SQS + dedicated workers.

### 4.4. Market Data Strategy

| API | Cache TTL | Max Stale Age |
|-----|-----------|---------------|
| Gold (XAU/USD spot) | 60 giây | 5 phút |
| Stock Indices | 60 giây | 5 phút |
| Individual Stocks | 60 giây | 5 phút |
| Crypto List (Top 10) | 60 giây | 5 phút |
| Individual Crypto | 60 giây | 5 phút |
| Historical Data | 5 phút | 30 phút |

**Nguyên tắc**:
- Backend tự chọn `interval` dựa trên `range`.
- Client chỉ truyền `range`.
- Stale-if-error: Có.
- Data status: `live`, `delayed`, `stale`.

### 4.5. News Ingestion

- **Lịch**: Mỗi 1 giờ.
- **Scheduler**: AWS EventBridge Scheduler (production), GitHub Actions (MVP).
- **Queue**: AWS SQS.
- **Worker**: Lambda Worker.
- **Scoring**: Rule-based, chưa dùng AI/LLM.

---

## 5. Data Model

### 5.1. Core Entities

```
User
  │
  ├── Documents (1:N)
  │     │
  │     ├── Datasets (1:N)
  │     │     └── Analysis Runs (1:N)
  │     │
  │     ├── Ingestion Jobs (1:N)
  │     │
  │     └── Chunks (1:N)
  │
  ├── Conversations (1:1 — single conversation per user)
  │     │
  │     ├── Messages (1:N)
  │     │
  │     └── Context Segments (1:N)
  │
  ├── Artifacts (1:N)
  │     └── Artifact Versions (1:N)
  │
  └── Tasks (1:N)
```

### 5.2. Bảng chính

| Bảng | Trách nhiệm |
|------|-------------|
| `documents` | Metadata tài liệu đầu vào dùng chung |
| `datasets` | Dữ liệu có cấu trúc trích xuất từ Documents |
| `ingestion_jobs` | Theo dõi pipeline xử lý file |
| `chunks` | Nội dung phục vụ RAG retrieval |
| `analysis_runs` | Lịch sử chạy model phân tích |
| `conversations` | Cuộc hội thoại duy nhất của user |
| `messages` | Lịch sử tin nhắn |
| `context_segments` | Phân chia ngữ cảnh làm việc |
| `artifacts` | Metadata của Note/Report |
| `artifact_versions` | Snapshot HTML của từng phiên bản |
| `tasks` | Yêu cầu của user và quá trình thực thi |

### 5.3. Lifecycle

| Entity | Trạng thái |
|--------|------------|
| Document | `uploaded` → `processing` → `ready` / `failed` |
| IngestionJob | `queued` → `running` → `succeeded` / `failed` |
| AnalysisRun | `pending` → `running` → `completed` / `failed` |
| Artifact | Không có lifecycle riêng ở MVP |
| Task | `pending` → `running` → `completed` / `failed` / `cancelled` |

---

## 6. API Contracts

### 6.1. Market APIs

| Method | Endpoint | Chức năng |
|--------|----------|-----------|
| GET | `/api/v1/market/gold` | Giá vàng XAU/USD |
| GET | `/api/v1/market/gold/history?range=1M` | Lịch sử giá vàng |
| GET | `/api/v1/market/stocks/indices` | 5 chỉ số: SPX, IXIC, DJI, VIX, RUT |
| GET | `/api/v1/market/stocks/indices/{symbol}` | Chi tiết một chỉ số |
| GET | `/api/v1/market/stocks/indices/{symbol}/history` | Lịch sử chỉ số |
| GET | `/api/v1/market/stocks/{symbol}` | Chi tiết cổ phiếu |
| GET | `/api/v1/market/stocks/{symbol}/history` | Lịch sử cổ phiếu |
| GET | `/api/v1/market/crypto` | Top 10 cryptocurrencies |
| GET | `/api/v1/market/crypto/{symbol}` | Chi tiết coin |
| GET | `/api/v1/market/crypto/{symbol}/history` | Lịch sử coin |
| GET | `/api/v1/market/news` | Danh sách tin, tìm kiếm, lọc |
| GET | `/api/v1/market/news/hot` | Tin nổi bật |

### 6.2. Documents API

| Method | Endpoint | Chức năng |
|--------|----------|-----------|
| POST | `/api/v1/documents` | Upload file |
| GET | `/api/v1/documents` | Danh sách tài liệu |
| GET | `/api/v1/documents/{id}` | Chi tiết tài liệu |
| DELETE | `/api/v1/documents/{id}` | Xóa tài liệu |

### 6.3. Reports API

| Method | Endpoint | Chức năng |
|--------|----------|-----------|
| POST | `/api/v1/reports` | Tạo report/note |
| GET | `/api/v1/reports` | Danh sách, có filter |
| GET | `/api/v1/reports/{id}` | Chi tiết report |
| DELETE | `/api/v1/reports/{id}` | Xóa report |
| GET | `/api/v1/reports/categories` | Danh sách category động |

### 6.4. Conversations API

| Method | Endpoint | Chức năng |
|--------|----------|-----------|
| GET | `/api/v1/conversations/current` | Lấy conversation duy nhất |
| GET | `/api/v1/conversations/current/messages` | Lấy toàn bộ lịch sử |
| POST | `/api/v1/conversations/current/messages` | Lưu message |
| POST | `/api/v1/conversations/current/reset-context` | Reset context |

### 6.5. Error Response Schema

```json
{
  "error": {
    "code": "MARKET_DATA_UNAVAILABLE",
    "message": "Gold market data is currently unavailable",
    "details": null
  }
}
```

---

## 7. Technical Stack

### 7.1. Frontend

| Công nghệ | Phiên bản | Mục đích |
|-----------|-----------|----------|
| React | 19.3.1 | UI framework |
| Vite | 8.4.0 | Build tool |
| JavaScript (ES Modules) | — | Ngôn ngữ |
| ESLint | 10.15.0 | Code quality |

### 7.2. Backend

| Công nghệ | Mục đích |
|-----------|----------|
| FastAPI | API framework |
| Pydantic | Schema validation |
| SQLite | Local database |
| Local Filesystem | Local file storage |
| pytest | Testing |
| tiktoken | Token counting |

### 7.3. RAG Stack

| Thành phần | Công nghệ |
|------------|-----------|
| Parsing | Python stdlib (csv, io) |
| Chunking | Custom structure-aware chunker |
| Tokenizer | tiktoken (cl100k_base) |
| Embedding | Đang benchmark: NVIDIA NIM → Cloudflare Workers AI |
| Vector Store | Chưa chọn (Chroma / Qdrant đang xem xét) |

### 7.4. AWS (Production)

| Dịch vụ | Mục đích |
|---------|----------|
| Cognito | Authentication |
| S3 | File storage, model weights cache |
| SQS | Job queue |
| EventBridge | Scheduler |
| Lambda | Workers |
| ECS Fargate | Container orchestration (đang đánh giá) |
| Secrets Manager | API keys |
| CloudWatch | Monitoring |

---

## 8. Deployment Strategy

### 8.1. Giai đoạn hiện tại: Local MVP

```
┌─────────────────┐      ┌─────────────────┐
│   React + Vite  │      │    FastAPI      │
│  localhost:5173 │──────│  localhost:8000 │
└─────────────────┘      └────────┬────────┘
                                  │
                    ┌─────────────┼─────────────┐
                    ▼             ▼             ▼
              ┌──────────┐ ┌──────────┐ ┌──────────┐
              │  SQLite  │ │  Local   │ │  Mock    │
              │  app.db  │ │ Storage  │ │ Provider │
              └──────────┘ └──────────┘ └──────────┘
```

### 8.2. Giai đoạn tiếp theo: AWS Migration

```
┌─────────────────┐
│  CloudFront     │
│  + S3 (static)  │
└────────┬────────┘
         │
┌────────▼────────┐      ┌─────────────────┐
│   ALB           │──────│  ECS Fargate    │
│                 │      │  (Backend)      │
└────────┬────────┘      └────────┬────────┘
         │                        │
    ┌────┴────┐              ┌────┴────┐
    │ Cognito │              │   RDS   │
    └─────────┘              │   S3    │
                             │   SQS   │
                             └─────────┘
```

### 8.3. Nguyên tắc migration

- **Không viết lại business logic** — chỉ thay storage/provider adapters.
- **Configuration-driven** — chuyển đổi qua environment variables.
- **EmbeddingProvider interface** — đổi provider không sửa RAG core.
- **Storage abstraction** — LocalFileStorage → S3Storage.

---

## 9. Open Questions & Future Work

### 9.1. Đang đánh giá

| Vấn đề | Trạng thái |
|--------|------------|
| Chọn embedding model production | Đang benchmark NVIDIA NIM, Cloudflare Workers AI |
| Vector store | Chưa chọn (Chroma / Qdrant) |
| Retrieval strategy | Cần benchmark Dense / Sparse / Hybrid |
| ECS Fargate vs EC2 | Cần benchmark chi phí thực tế |

### 9.2. Chưa triển khai

- [ ] Agent Runtime hoàn chỉnh
- [ ] LLM integration
- [ ] RAG retrieval end-to-end
- [ ] Anomaly Detection model
- [ ] EDA pipeline tự động
- [ ] AWS deployment
- [ ] CI/CD pipeline
- [ ] Monitoring & alerting
- [ ] PDF parser
- [ ] Excel parser
- [ ] Word parser

### 9.3. Cần làm rõ

- Chính sách xóa Document khi có Dataset/Chunk/AnalysisRun liên quan.
- Cách lưu Dataset lớn (Parquet? Database riêng?).
- Cách lưu kết quả AnalysisRun khi dữ liệu lớn.
- Chính sách versioning khi user cập nhật file.

---

## 10. Glossary

| Thuật ngữ | Định nghĩa |
|-----------|------------|
| **Artifact** | Kết quả có thể lưu trữ (Note hoặc Report HTML) |
| **Chunk** | Đoạn nội dung được trích xuất từ Document, phục vụ retrieval |
| **Context Segment** | Phân chia ngữ cảnh làm việc trong conversation |
| **ParsedBlock** | Đơn vị cấu trúc logic của tài liệu sau khi parse |
| **Summary Carryover** | Bản tóm tắt ngắn từ context cũ chuyển sang STM mới |
| **Stale-if-error** | Chính sách trả dữ liệu cũ khi provider lỗi |
| **Tool Wrapper** | Lớp trung gian kết nối Agent với Backend API |

---

## 11. Revision History

| Phiên bản | Ngày | Thay đổi |
|-----------|------|----------|
| v1.0 | 07/12/2026 | Tài liệu requirement ban đầu, tổng hợp từ quá trình phát triển |

---