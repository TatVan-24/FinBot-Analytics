# Financial Analysis Platform — Backend Architecture Document

**Phiên bản**: v3.0  
**Ngày**: 14/12/2026  
**Trạng thái**: RAG E2E + Generation Control Plane + Deletion Workflow  
**Tác giả**: Tài liệu tổng hợp từ các contract đã chốt

---

## Mục lục

1. [Tổng quan](#1-tổng-quan)
2. [Phân rã chức năng theo Requirements](#2-phân-rã-chức-năng-theo-requirements)
3. [Mapping thành các methods](#3-mapping-thành-các-methods)
4. [Cấu trúc Backend](#4-cấu-trúc-backend)
5. [Sơ đồ kiến trúc](#5-sơ-đồ-kiến-trúc)
6. [Thiết kế cơ sở dữ liệu & lưu trữ](#6-thiết-kế-cơ-sở-dữ-liệu--lưu-trữ)
7. [Đặc tả API / Hợp đồng giao tiếp](#7-đặc-tả-api--hợp-đồng-giao-tiếp)
8. [Luồng nghiệp vụ & xử lý bất đồng bộ](#8-luồng-nghiệp-vụ--xử-lý-bất-đồng-bộ)
9. [Xác thực, phân quyền & bảo mật](#9-xác-thực-phân-quyền--bảo-mật)
10. [Kiểm thử & hướng dẫn phát triển local](#10-kiểm-thử--hướng-dẫn-phát-triển-local)
11. [Lịch sử cập nhật](#11-lịch-sử-cập-nhật)

---

## 1. Tổng quan

### 1.1. Mục đích tài liệu

Tài liệu này mô tả kiến trúc Backend của **Financial Analysis Platform** — một nền tảng nghiên cứu tài chính thông minh, tích hợp Agent AI làm trung tâm điều phối. Backend bao gồm:

- **Backend Platform**: quản lý dữ liệu nghiệp vụ, persistence, authorization, orchestration.
- **RAG Domain**: xử lý parse, chunk, embed, index, retrieval — biến tài liệu thành tri thức có thể tìm kiếm.
- **Shared Foundation**: authentication, storage, job management, artifact versioning.

### 1.2. Mental Model

Hệ thống được thiết kế theo ẩn dụ **"ngôi nhà với các gian phòng"**:

```
┌─────────────────────────────────────────────────────────────────┐
│                   FINANCIAL ANALYSIS PLATFORM                   │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐       │
│  │Workspace │  │ Analyze  │  │ Anomaly  │  │ Reports  │       │
│  │(Market)  │  │ (Agent)  │  │Detection │  │ (Notes)  │       │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘       │
│       │              │              │              │            │
│       └──────────────┴──────────────┴──────────────┘            │
│                          │                                      │
│                    ┌─────▼─────┐                                │
│                    │  Backend  │                                │
│                    │  Platform │                                │
│                    └─────┬─────┘                                │
│                          │                                      │
│       ┌──────────────────┼──────────────────┐                  │
│       │                  │                  │                  │
│  ┌────▼────┐      ┌──────▼──────┐    ┌──────▼──────┐          │
│  │   RAG   │      │  Documents  │    │  Anomaly    │          │
│  │ Domain  │      │   Storage   │    │   Engine    │          │
│  └─────────┘      └─────────────┘    └─────────────┘          │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

- **Các sidebar** là các gian phòng chức năng (Workspace, Analyze, Anomaly, Reports, Documents).
- **Backend Platform** là hệ thống nước — cung cấp dữ liệu, persistence, authorization.
- **RAG Domain** là hệ thống tri thức — biến tài liệu thành vector có thể tìm kiếm.
- **Agent Runtime** là mạch điện chạy xuyên suốt, điều phối các capability.

### 1.3. Nguyên tắc kiến trúc cốt lõi

| Nguyên tắc | Ý nghĩa |
|-----------|---------|
| **Domain Ownership** | RAG sở hữu logic RAG; Backend sở hữu persistence và authorization |
| **Two-Database Separation** | `app.db` (Backend) và `index.db` (RAG) độc lập, không dùng chung transaction |
| **Control Plane / Data Plane** | Backend quyết định lifecycle; RAG thực thi physical operations |
| **Fail-Closed Security** | Khi có lỗi consistency, từ chối trả kết quả thay vì trả partial |
| **Shared Document Storage** | Upload từ Documents hay Analyze đều tạo cùng một Document |
| **Consumer Independence** | UI và Agent đều có thể sử dụng domain qua interface |

---

## 2. Phân rã chức năng theo Requirements

### 2.1. FR-01: Workspace — Financial Dashboard

**Phạm vi**: Guest + Authenticated User

**Mục tiêu**: Hiển thị tổng quan thị trường tài chính.

| Khu vực | Nội dung | Nguồn dữ liệu |
|---------|----------|---------------|
| Market Overview | Giá vàng (XAU/USD), S&P 500, Bitcoin | Market Data APIs |
| Market Trends | Biểu đồ biến động giá theo thời gian | Historical APIs |
| Hot News | Tin nổi bật dạng banner carousel | News API |
| Market News | Danh sách tin có tìm kiếm, lọc, phân trang | News API |
| Watchlist | Tài sản theo dõi cá nhân | User data |

### 2.2. FR-02: Analyze — Financial Research Agent

**Phạm vi**: Authenticated User only

**Mục tiêu**: Trung tâm điều phối của hệ thống. Agent nhận yêu cầu bằng ngôn ngữ tự nhiên, lập kế hoạch và thực thi thông qua các tools.

**Khả năng của Agent**:
- Phân tích thông tin tài chính
- Phân tích tài liệu user upload
- Truy vấn Workspace để tổng hợp dữ liệu thị trường
- Gọi Anomaly Detection để đánh giá rủi ro
- Tạo notes và reports HTML
- Đọc, chỉnh sửa hoặc xóa report theo yêu cầu
- Quản lý tài liệu theo yêu cầu user

**Kiến trúc Conversation**: Single Conversation với Reset Context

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

### 2.3. FR-03: Anomaly Detection

**Phạm vi**: Authenticated User only

**Mục tiêu**: Phát hiện các bất thường trong dữ liệu tài chính. Có hai cách sử dụng:

1. **User trực tiếp** vào sidebar Anomaly Detection
2. **Agent ở FR-02** gọi Anomaly Detection thông qua tool

### 2.4. FR-04: Authentication

**Phạm vi**: Toàn hệ thống

**Mục tiêu**: Xác thực người dùng thông qua AWS Cognito.

### 2.5. FR-05: Reports Management

**Phạm vi**: Authenticated User only

**Mục tiêu**: Quản lý các HTML reports và notes do Agent tạo.

**Phân biệt Note và Report**:

| Loại | Mục đích | Đặc điểm |
|------|----------|----------|
| **Note** | Ghi chú kiến thức | Tóm tắt, mind map, định nghĩa ngắn, bố cục linh hoạt |
| **Report** | Báo cáo chính thức | Cấu trúc rõ ràng, formal, có mục lục, căn lề, header/footer |

**Định dạng**: Cả hai đều lưu dưới dạng HTML, khác nhau ở `artifact_type` và template.

### 2.6. FR-06: Documents Management

**Phạm vi**: Authenticated User only

**Mục tiêu**: Quản lý tài liệu đã upload — nguồn dữ liệu dùng chung cho RAG, Agent và Anomaly Detection.

**Nguyên tắc kiến trúc**:
- **Shared Document Storage**: Upload từ Documents hay Analyze đều tạo cùng một Document
- **Không tạo bản sao riêng** cho từng module
- **Agent không truy cập DB/filesystem trực tiếp** — gọi capability qua backend

### 2.7. FR-07: RAG Pipeline — Knowledge Retrieval

**Phạm vi**: Authenticated User only

**Mục tiêu**: Biến tài liệu thành tri thức có thể tìm kiếm ngữ nghĩa, phục vụ Agent retrieval.

**Luồng xử lý**:

```
Document Upload
    ↓
Parser (TXT/MD/PDF/CSV)
    ↓
ParsedBlock[] (intermediate representation)
    ↓
StructureAwareChunker
    ├── Semantic splitting
    ├── Heading hierarchy preservation
    ├── Token-budgeted overlap
    └── Provenance tracking
    ↓
Chunk[] (5 tiers: Identity, Content, Provenance, Context, Reproducibility)
    ↓
EmbeddingService
    ├── NVIDIA NIM provider (default)
    ├── Batching (configurable batch size)
    ├── Usage tracking (tokens, latency, errors)
    └── Model metadata (provider, model, dimension)
    ↓
EmbeddedChunk[] (chunk_id + vector + model + dimension)
    ↓
IndexingService
    └── SQLiteIndexStore (index.db)
    ↓
Retrieval
    ├── Query embedding (input_type="query")
    ├── Filtered exact search (cosine similarity)
    ├── Security boundary (allowed_document_ids từ Backend)
    └── RetrievalResult[] (chunk_id, score, metadata - KHÔNG có text)
    ↓
Backend Hydration
    ├── ChunkRepository.get_by_ids()
    ├── Ownership check (owner_id)
    └── Content retrieval từ app.db
    ↓
Reranking (chưa implement)
    ↓
Agent Context
```

---

## 3. Mapping thành các methods

### 3.1. Bảng mapping FR → Service → Method

| FR | Service | Method chính | Trách nhiệm |
|----|---------|--------------|-------------|
| **FR-01** | MarketService | `get_gold()`, `get_indices()`, `get_stock()`, `get_crypto()`, `get_history()`, `get_news()`, `get_hot_news()` | Lấy dữ liệu thị trường từ provider, cache, normalize |
| **FR-02** | ConversationService | `create_conversation()`, `list_conversations()`, `get_conversation()`, `create_message()`, `reset_context()` | Quản lý hội thoại và context segments |
| **FR-02** | ArtifactService | `create_artifact()`, `list_artifacts()`, `get_artifact()`, `create_version()`, `list_versions()` | Quản lý Notes/Reports với versioning |
| **FR-03** | AnomalyService | `create_dataset()`, `run_prediction()`, `get_results()` | Xử lý dataset và chạy anomaly detection |
| **FR-04** | AuthService | `verify_token()`, `get_current_user()` | Xác thực Cognito JWT |
| **FR-05** | ArtifactService | (chung với FR-02) | Quản lý Reports |
| **FR-06** | DocumentService | `upload_document()`, `list_documents()`, `get_document()`, `delete_document()` | Quản lý tài liệu upload |
| **FR-07** | RAG Pipeline | `parse()`, `chunk()`, `embed()`, `index()`, `retrieve()` | Xử lý tài liệu thành tri thức |
| **FR-07** | GenerationControlService | `create_generation()`, `activate_generation()`, `seal_generation()` | Quản lý lifecycle generation |
| **FR-07** | DeletionService | `request_deletion()`, `confirm_deletion()`, `execute_deletion()` | Xóa tài liệu với archive |

### 3.2. Mapping chi tiết RAG Pipeline

| Bước | Component | Method | Input | Output |
|------|-----------|--------|-------|--------|
| Parse | Parser | `parse_text()`, `parse_csv()` | `bytes` | `ParsedBlock[]` hoặc `CSVParseResult` |
| Chunk | StructureAwareChunker | `chunk()` | `ParsedBlock[]` | `Chunk[]` |
| Embed | EmbeddingService | `embed_chunks()` | `Chunk[]` | `EmbeddedChunk[]` |
| Index | IndexingService | `index_chunks()` | `Chunk[]`, `generation_id` | `IndexingResult` |
| Retrieve | RetrievalService | `retrieve()` | `query`, `document_ids`, `generation_id` | `RetrievalResult[]` |
| Hydrate | ChunkRepository | `get_by_ids()` | `chunk_ids`, `owner_id` | `Chunk[]` với content |

---

## 4. Cấu trúc Backend

### 4.1. Cấu trúc thư mục

```
src/
├── backend/                          # Backend Platform
│   ├── api/                          # HTTP layer
│   │   ├── dependencies/
│   │   │   └── auth.py              # Authentication dependency
│   │   ├── routes/
│   │   │   ├── health.py            # Health check
│   │   │   ├── market.py            # Market data APIs
│   │   │   ├── documents.py         # Document management
│   │   │   ├── conversations.py     # Conversation management
│   │   │   └── reports.py           # Reports/Notes management
│   │   └── router.py                # API router aggregation
│   │
│   ├── core/                         # Core infrastructure
│   │   ├── config.py                # Configuration management
│   │   ├── database.py              # SQLite connection & migrations
│   │   ├── exceptions.py            # Exception handlers
│   │   └── logging.py               # Logging configuration
│   │
│   ├── repositories/                 # Data access layer
│   │   ├── document_repository.py
│   │   ├── chunk_repository.py
│   │   ├── dataset_repository.py
│   │   ├── ingestion_job_repository.py
│   │   ├── analysis_run_repository.py
│   │   ├── conversation_repository.py
│   │   ├── message_repository.py
│   │   ├── artifact_repository.py
│   │   └── artifact_version_repository.py
│   │
│   ├── schemas/                      # Pydantic schemas
│   │   ├── common.py
│   │   ├── documents/
│   │   ├── market/
│   │   ├── conversations/
│   │   └── reports/
│   │
│   ├── services/                     # Business logic
│   │   ├── documents/
│   │   │   └── service.py           # DocumentService
│   │   ├── conversations/
│   │   │   └── service.py           # ConversationService
│   │   ├── artifacts/
│   │   │   └── service.py           # ArtifactService
│   │   ├── market/
│   │   │   ├── service.py           # MarketService
│   │   │   ├── cache.py             # InMemoryTTLCache
│   │   │   ├── provider.py          # MarketProvider interface
│   │   │   └── mock_provider.py     # MockMarketProvider
│   │   └── ingestion/
│   │       └── service.py           # IngestionService (chưa implement)
│   │
│   ├── storage/                      # File storage abstraction
│   │   └── local_file_storage.py    # LocalFileStorage
│   │
│   ├── tests/                        # Backend tests
│   │   ├── test_document_service.py
│   │   ├── test_documents_api.py
│   │   ├── test_report_service.py
│   │   ├── test_reports_api.py
│   │   ├── test_conversation_service.py
│   │   ├── test_conversations_api.py
│   │   └── test_knowledge_repositories.py
│   │
│   ├── data/                         # SQLite database
│   │   └── app.db                   # Backend database
│   │
│   ├── app.py                        # FastAPI application
│   └── requirements.txt
│
├── rag/                              # RAG Domain
│   ├── ingestion/                    # Parsing
│   │   ├── schemas.py               # ParsedBlock schema
│   │   ├── identity.py              # Block ID generation
│   │   └── parsers/
│   │       ├── text_parser.py       # TXT/MD parser
│   │       └── csv_parser.py        # CSV parser
│   │
│   ├── chunking/                     # Chunking
│   │   ├── schemas.py               # Chunk schema (5 tiers)
│   │   ├── identity.py              # Chunk ID generation
│   │   ├── config.py                # ChunkingConfig
│   │   ├── tokenizer.py             # TokenCounter interface
│   │   ├── semantic_splitter.py     # Semantic splitting
│   │   └── structure_aware.py       # Structure-aware chunking
│   │
│   ├── embedding/                    # Embedding
│   │   ├── schemas.py               # EmbeddingResponse, EmbeddedChunk
│   │   ├── config.py                # EmbeddingSettings
│   │   ├── provider.py              # EmbeddingProvider interface
│   │   ├── service.py               # EmbeddingService
│   │   ├── factory.py               # Provider factory
│   │   ├── usage.py                 # Usage tracking
│   │   └── nvidia_provider.py       # NVIDIA NIM adapter
│   │
│   ├── indexing/                     # Indexing
│   │   ├── store.py                 # SQLiteIndexStore
│   │   ├── service.py               # IndexingService
│   │   └── generation.py            # GenerationRepository
│   │
│   ├── retrieval/                    # Retrieval
│   │   ├── schemas.py               # RetrievalResult
│   │   └── service.py               # RetrievalService
│   │
│   ├── reranking/                    # Reranking (chưa implement)
│   │
│   ├── citations/                    # Citations (chưa implement)
│   │
│   ├── evaluation/                   # Evaluation (chưa implement)
│   │
│   ├── tests/                        # RAG tests
│   │   ├── test_chunking_foundation.py
│   │   ├── test_structure_aware.py
│   │   ├── test_semantic_splitter.py
│   │   ├── test_embedding_service.py
│   │   ├── test_indexing.py
│   │   ├── test_retrieval.py
│   │   └── test_generation.py
│   │
│   └── data/                         # SQLite database
│       └── index.db                 # RAG index database
│
├── agent/                            # Agent Runtime (chưa implement)
│
├── models/                           # ML models (chưa implement)
│
└── frontend/                         # React + Vite frontend
```

### 4.2. Phân chia trách nhiệm

| Tầng | Trách nhiệm | Ví dụ |
|------|-------------|-------|
| **API Layer** | Nhận request HTTP, validate input, trả response | FastAPI routes |
| **Service Layer** | Điều phối use case, quản lý transaction | DocumentService, ConversationService |
| **Repository Layer** | Truy vấn database, enforce ownership | DocumentRepository, ChunkRepository |
| **Domain Layer** | Business logic chuyên biệt | RAG parsing/chunking, Anomaly detection |
| **Infrastructure Layer** | Persistence, external services | SQLite, file storage, embedding API |

---

## 5. Sơ đồ kiến trúc

### 5.1. System Level Diagram

```mermaid
graph TB
    subgraph "Frontend (React + Vite)"
        FE[Frontend]
    end
    
    subgraph "Backend Platform (FastAPI)"
        API[API Routes]
        AUTH[Authentication]
        DOC[Document Service]
        CONV[Conversation Service]
        ART[Artifact Service]
        MKT[Market Service]
        ING[Ingestion Orchestrator]
        RET[Retrieval Orchestrator]
        CTRL[Generation Control Plane]
        DEL[Deletion Service]
    end
    
    subgraph "RAG Domain"
        PAR[Parser]
        CHK[Chunker]
        EMB[Embedding Service]
        IDX[Indexing Service]
        SRE[Retrieval Service]
        REG[Generation Registry]
    end
    
    subgraph "Storage"
        APP[(app.db<br/>Backend)]
        IDX_DB[(index.db<br/>RAG)]
        FS[Local File Storage]
        ARCH[Archive Storage]
    end
    
    subgraph "External Services"
        COG[AWS Cognito]
        NVIDIA[NVIDIA NIM API]
        NEWS[News APIs]
        MARKET[Market Data APIs]
    end
    
    FE --> API
    API --> AUTH
    AUTH --> COG
    
    API --> DOC
    API --> CONV
    API --> ART
    API --> MKT
    API --> ING
    API --> RET
    API --> CTRL
    API --> DEL
    
    MKT --> NEWS
    MKT --> MARKET
    
    ING --> PAR
    ING --> CHK
    ING --> EMB
    ING --> IDX
    
    RET --> SRE
    RET --> DOC
    
    CTRL --> REG
    
    EMB --> NVIDIA
    
    DOC --> APP
    CONV --> APP
    ART --> APP
    ING --> APP
    DEL --> APP
    
    PAR --> CHK
    CHK --> EMB
    EMB --> IDX
    IDX --> IDX_DB
    REG --> IDX_DB
    
    SRE --> IDX_DB
    RET --> APP
    
    DOC --> FS
    ING --> FS
    DEL --> FS
    DEL --> ARCH
```

### 5.2. Context Level Diagram

```mermaid
graph TB
    subgraph "User"
        U[Authenticated User]
    end
    
    subgraph "Financial Analysis Platform"
        subgraph "Backend"
            BE[Backend Platform]
        end
        subgraph "RAG"
            RAG[RAG Domain]
        end
    end
    
    subgraph "External"
        COG[AWS Cognito]
        NVIDIA[NVIDIA NIM]
        NEWS[News Provider]
        MARKET[Market Data Provider]
        S3[AWS S3 Archive]
    end
    
    U -->|HTTP Requests| BE
    BE -->|Verify JWT| COG
    BE -->|Orchestrate| RAG
    RAG -->|Embed text| NVIDIA
    BE -->|Fetch news| NEWS
    BE -->|Fetch market data| MARKET
    BE -->|Archive data| S3
```

### 5.3. Component Level Diagram — Backend

```mermaid
graph TB
    subgraph "API Layer"
        ROUTES[API Routes]
        DEPS[Dependencies]
    end
    
    subgraph "Service Layer"
        DOC_SVC[DocumentService]
        CONV_SVC[ConversationService]
        ART_SVC[ArtifactService]
        MKT_SVC[MarketService]
        ING_SVC[IngestionService]
        RET_SVC[RetrievalService]
        GEN_SVC[GenerationControlService]
        DEL_SVC[DeletionService]
    end
    
    subgraph "Repository Layer"
        DOC_REPO[DocumentRepository]
        CONV_REPO[ConversationRepository]
        ART_REPO[ArtifactRepository]
        CHUNK_REPO[ChunkRepository]
        JOB_REPO[IngestionJobRepository]
    end
    
    subgraph "Infrastructure"
        DB[(app.db)]
        FS[LocalFileStorage]
        CACHE[InMemoryTTLCache]
    end
    
    ROUTES --> DEPS
    ROUTES --> DOC_SVC
    ROUTES --> CONV_SVC
    ROUTES --> ART_SVC
    ROUTES --> MKT_SVC
    
    DOC_SVC --> DOC_REPO
    DOC_SVC --> FS
    
    CONV_SVC --> CONV_REPO
    
    ART_SVC --> ART_REPO
    
    MKT_SVC --> CACHE
    
    ING_SVC --> JOB_REPO
    ING_SVC --> CHUNK_REPO
    ING_SVC --> DOC_REPO
    
    RET_SVC --> CHUNK_REPO
    
    DOC_REPO --> DB
    CONV_REPO --> DB
    ART_REPO --> DB
    CHUNK_REPO --> DB
    JOB_REPO --> DB
```

### 5.4. Component Level Diagram — RAG

```mermaid
graph TB
    subgraph "Ingestion Pipeline"
        PAR[Parser]
        CHK[StructureAwareChunker]
        SPLIT[SemanticSplitter]
    end
    
    subgraph "Embedding Pipeline"
        EMB_SVC[EmbeddingService]
        EMB_PROV[EmbeddingProvider]
        USAGE[UsageTracker]
    end
    
    subgraph "Indexing Pipeline"
        IDX_SVC[IndexingService]
        IDX_STORE[SQLiteIndexStore]
        GEN_REPO[GenerationRepository]
    end
    
    subgraph "Retrieval Pipeline"
        RET_SVC[RetrievalService]
    end
    
    subgraph "Storage"
        IDX_DB[(index.db)]
    end
    
    PAR --> CHK
    CHK --> SPLIT
    SPLIT --> CHK
    
    CHK --> EMB_SVC
    EMB_SVC --> EMB_PROV
    EMB_SVC --> USAGE
    
    EMB_SVC --> IDX_SVC
    IDX_SVC --> IDX_STORE
    IDX_SVC --> GEN_REPO
    
    IDX_STORE --> IDX_DB
    GEN_REPO --> IDX_DB
    
    RET_SVC --> IDX_STORE
    RET_SVC --> EMB_SVC
```

### 5.5. Sequence Diagram — Document Upload & Ingestion

```mermaid
sequenceDiagram
    participant U as User
    participant FE as Frontend
    participant API as Documents API
    participant DS as DocumentService
    participant FS as FileStorage
    participant DB as app.db
    participant INJ as IngestionService
    participant RAG as RAG Pipeline
    
    U->>FE: Upload PDF
    FE->>API: POST /documents
    API->>DS: upload_document()
    DS->>FS: save(file_bytes)
    FS-->>DS: storage_key
    DS->>DB: INSERT document (status=uploaded)
    DS-->>API: Document metadata
    API-->>FE: 201 Created
    FE-->>U: Hiển thị document
    
    Note over DS,INJ: Background processing (Async)
    DS->>INJ: trigger_ingestion(document_id)
    INJ->>DB: INSERT ingestion_job (status=queued)
    INJ->>DB: UPDATE document (status=processing)
    
    INJ->>RAG: parse_and_chunk(file_bytes)
    RAG-->>INJ: list[Chunk]
    
    INJ->>DB: INSERT chunks
    INJ->>RAG: embed_and_index(chunks, generation_id)
    RAG-->>INJ: IndexingResult
    
    INJ->>DB: UPDATE job (status=succeeded)
    INJ->>DB: UPDATE document (status=ready)
```

### 5.6. Sequence Diagram — Retrieval Flow

```mermaid
sequenceDiagram
    participant U as User
    participant BE as Backend
    participant CTRL as Control Plane
    participant RAG as RAG
    participant APP as app.db
    participant IDX as index.db
    
    U->>BE: Query: "Tóm tắt báo cáo Q3"
    BE->>BE: Xác thực user → owner_id
    BE->>APP: Lấy allowed_document_ids (owner_id, status=ready)
    APP-->>BE: [doc_001, doc_002]
    
    BE->>CTRL: Lấy active_generation_id
    CTRL-->>BE: gen_002
    
    BE->>RAG: retrieve(query, document_ids, generation_id)
    RAG->>RAG: Embed query → query_vector
    RAG->>IDX: search(query_vector, document_ids, model, dimension)
    IDX-->>RAG: RetrievalResult[] (chunk_id, score)
    RAG-->>BE: [chunk_001, chunk_002, chunk_003]
    
    BE->>APP: get_by_ids(chunk_ids, owner_id)
    APP-->>BE: Chunk content + metadata
    
    BE->>BE: Kiểm tra consistency
    Note over BE: Nếu thiếu chunk → fail request
    
    BE-->>U: Context cho LLM
```

---

## 6. Thiết kế cơ sở dữ liệu & lưu trữ

### 6.1. Two-Database Architecture

**Tại sao tách hai database?**

| Database | Vị trí | Trách nhiệm | Dữ liệu |
|----------|--------|-------------|---------|
| **app.db** | `src/backend/data/app.db` | Source of truth cho nghiệp vụ | Documents, chunks (content), ownership, metadata |
| **index.db** | `src/rag/data/index.db` | Vector index cho retrieval | Vectors, embedding metadata, generation registry |

**Nguyên tắc**:
- Hai database độc lập, không dùng chung transaction
- Backend sở hữu content và ownership
- RAG sở hữu vector index và retrieval logic
- Liên kết qua `chunk_id` và `document_id`

### 6.2. Backend Database Schema (app.db)

#### 6.2.1. Core Tables

**documents**
```sql
CREATE TABLE documents (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    file_extension TEXT NOT NULL,
    content_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    storage_key TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'uploaded'
        CHECK (status IN ('uploaded', 'processing', 'ready', 'failed')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX idx_documents_owner_status ON documents(owner_id, status);
CREATE UNIQUE INDEX idx_documents_id_owner ON documents(id, owner_id);
```

**chunks**
```sql
CREATE TABLE chunks (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    content TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    token_count INTEGER,
    created_at TEXT NOT NULL,
    FOREIGN KEY (document_id, owner_id)
        REFERENCES documents(id, owner_id)
        ON DELETE RESTRICT,
    UNIQUE (document_id, chunk_index)
);

CREATE INDEX idx_chunks_document ON chunks(document_id, chunk_index);
CREATE INDEX idx_chunks_owner ON chunks(owner_id);
```

**datasets**
```sql
CREATE TABLE datasets (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    schema_json TEXT NOT NULL DEFAULT '{}',
    row_count INTEGER NOT NULL DEFAULT 0 CHECK (row_count >= 0),
    metadata_json TEXT NOT NULL DEFAULT '{}',
    data_storage_key TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (id, owner_id),
    FOREIGN KEY (document_id, owner_id)
        REFERENCES documents(id, owner_id)
        ON DELETE RESTRICT
);

CREATE INDEX idx_datasets_owner_created ON datasets(owner_id, created_at DESC);
CREATE INDEX idx_datasets_document ON datasets(document_id);
```

**ingestion_jobs**
```sql
CREATE TABLE ingestion_jobs (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    job_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    attempt INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    started_at TEXT,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (document_id, owner_id)
        REFERENCES documents(id, owner_id)
        ON DELETE RESTRICT
);

CREATE INDEX idx_ingestion_jobs_owner_status ON ingestion_jobs(owner_id, status);
CREATE INDEX idx_ingestion_jobs_document ON ingestion_jobs(document_id);
```

**analysis_runs**
```sql
CREATE TABLE analysis_runs (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    dataset_id TEXT NOT NULL,
    analysis_type TEXT NOT NULL,
    model_name TEXT NOT NULL,
    model_version TEXT,
    parameters_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'running', 'completed', 'failed')),
    result_json TEXT,
    result_storage_key TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    FOREIGN KEY (dataset_id, owner_id)
        REFERENCES datasets(id, owner_id)
        ON DELETE RESTRICT
);

CREATE INDEX idx_analysis_runs_owner_created ON analysis_runs(owner_id, created_at DESC);
CREATE INDEX idx_analysis_runs_dataset ON analysis_runs(dataset_id, created_at DESC);
```

#### 6.2.2. Conversation Tables

**conversations**
```sql
CREATE TABLE conversations (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT 'New conversation',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX idx_conversations_owner_updated ON conversations(owner_id, updated_at DESC);
```

**messages**
```sql
CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    attachments TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (conversation_id)
        REFERENCES conversations(id)
        ON DELETE CASCADE
);

CREATE INDEX idx_messages_conversation_created ON messages(conversation_id, created_at);
```

**context_segments**
```sql
CREATE TABLE context_segments (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    segment_index INTEGER NOT NULL,
    summary TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (conversation_id)
        REFERENCES conversations(id)
        ON DELETE CASCADE
);

CREATE INDEX idx_context_segments_conversation ON context_segments(conversation_id, segment_index);
```

#### 6.2.3. Artifact Tables

**artifacts**
```sql
CREATE TABLE artifacts (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'REPORT'
        CHECK (type IN ('NOTE', 'REPORT')),
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'completed')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX idx_artifacts_owner_type ON artifacts(owner_id, type);
CREATE INDEX idx_artifacts_category ON artifacts(category);
```

**artifact_versions**
```sql
CREATE TABLE artifact_versions (
    id TEXT PRIMARY KEY,
    artifact_id TEXT NOT NULL,
    version_number INTEGER NOT NULL,
    task_id TEXT,
    summary TEXT,
    html TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (artifact_id)
        REFERENCES artifacts(id)
        ON DELETE CASCADE,
    UNIQUE (artifact_id, version_number)
);

CREATE INDEX idx_artifact_versions_artifact ON artifact_versions(artifact_id, version_number DESC);
```

#### 6.2.4. Generation Control Plane Tables

**rag_namespaces**
```sql
CREATE TABLE rag_namespaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    active_generation_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (id, active_generation_id)
        REFERENCES rag_index_generations(namespace_id, id)
        ON DELETE RESTRICT
);
```

**rag_index_generations**
```sql
CREATE TABLE rag_index_generations (
    id TEXT PRIMARY KEY,
    namespace_id TEXT NOT NULL,
    status TEXT NOT NULL
        CHECK (status IN (
            'building', 'validating', 'ready',
            'active', 'retired', 'failed'
        )),
    compatibility_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    activated_at TEXT,
    retired_at TEXT,
    UNIQUE (namespace_id, id),
    FOREIGN KEY (namespace_id)
        REFERENCES rag_namespaces(id)
        ON DELETE RESTRICT
);

CREATE UNIQUE INDEX idx_rag_active_generation
ON rag_index_generations(namespace_id)
WHERE status = 'active';

CREATE INDEX idx_rag_generations_namespace_status
ON rag_index_generations(namespace_id, status);
```

#### 6.2.5. Deletion & Archive Tables

**deletion_operations**
```sql
CREATE TABLE deletion_operations (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN (
        'pending_archive', 'archiving', 'verifying',
        'publishing', 'purging', 'completed', 'failed'
    )),
    created_at TEXT NOT NULL,
    confirmed_at TEXT,
    started_at TEXT,
    completed_at TEXT,
    error_message TEXT,
    attempt INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
```

**archive_manifests**
```sql
CREATE TABLE archive_manifests (
    id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN (
        'staging', 'verifying', 'verified', 'published', 'failed'
    )),
    schema_version TEXT NOT NULL,
    manifest_checksum TEXT NOT NULL,
    created_at TEXT NOT NULL,
    verified_at TEXT,
    published_at TEXT,
    FOREIGN KEY (operation_id) REFERENCES deletion_operations(id)
);
```

**archive_objects**
```sql
CREATE TABLE archive_objects (
    id TEXT PRIMARY KEY,
    manifest_id TEXT NOT NULL,
    object_type TEXT NOT NULL CHECK (object_type IN (
        'dataset_snapshot', 'analysis_run_result'
    )),
    source_id TEXT NOT NULL,
    storage_key TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    checksum_algorithm TEXT NOT NULL DEFAULT 'sha256',
    checksum_value TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('staging', 'published', 'failed')),
    created_at TEXT NOT NULL,
    FOREIGN KEY (manifest_id) REFERENCES archive_manifests(id)
);
```

**deletion_purge_steps**
```sql
CREATE TABLE deletion_purge_steps (
    id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL,
    step_name TEXT NOT NULL CHECK (step_name IN (
        'fence_ingestion', 'purge_rag_vectors', 'purge_chunks',
        'purge_analysis_runs', 'purge_datasets',
        'delete_source_storage', 'delete_document'
    )),
    status TEXT NOT NULL CHECK (status IN (
        'pending', 'running', 'completed', 'failed'
    )),
    attempt INTEGER NOT NULL DEFAULT 0,
    started_at TEXT,
    completed_at TEXT,
    error_message TEXT,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (operation_id) REFERENCES deletion_operations(id)
);
```

### 6.3. RAG Index Database Schema (index.db)

**index_generations**
```sql
CREATE TABLE index_generations (
    generation_id TEXT PRIMARY KEY,
    creation_operation_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL
        CHECK (status IN ('open', 'sealed')),
    compatibility_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    sealed_at TEXT
);
```

**indexed_chunks**
```sql
CREATE TABLE indexed_chunks (
    generation_id TEXT NOT NULL,
    chunk_id TEXT NOT NULL,
    document_id TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    vector_json TEXT NOT NULL,
    model TEXT NOT NULL,
    dimension INTEGER NOT NULL CHECK (dimension > 0),
    metadata_json TEXT NOT NULL,
    indexed_at TEXT NOT NULL,
    PRIMARY KEY (generation_id, chunk_id)
);

CREATE INDEX idx_indexed_chunks_document
ON indexed_chunks(document_id, chunk_index);
```

### 6.4. File Storage

**Local File Storage**
- Vị trí: `src/backend/storage/uploads/`
- Storage key: UUID với extension (ví dụ: `abc123def456.pdf`)
- Atomic write: ghi vào file tạm rồi rename
- Path traversal protection: validate storage key

**Archive Storage**
- Local MVP: `src/rag/data/archive/`
- Production: AWS S3 (chưa implement)
- Format: ZIP + manifest.json
- Checksum: SHA-256

---

## 7. Đặc tả API / Hợp đồng giao tiếp

### 7.1. Market APIs

| Method | Endpoint | Chức năng | Response |
|--------|----------|-----------|----------|
| GET | `/api/v1/market/gold` | Giá vàng XAU/USD | `GoldResponse` |
| GET | `/api/v1/market/gold/history?range=1M` | Lịch sử giá vàng | `HistoricalResponse` |
| GET | `/api/v1/market/stocks/indices` | 5 chỉ số: SPX, IXIC, DJI, VIX, RUT | `StockIndicesResponse` |
| GET | `/api/v1/market/stocks/indices/{symbol}` | Chi tiết một chỉ số | `StockResponse` |
| GET | `/api/v1/market/stocks/indices/{symbol}/history` | Lịch sử chỉ số | `HistoricalResponse` |
| GET | `/api/v1/market/stocks/{symbol}` | Chi tiết cổ phiếu | `StockResponse` |
| GET | `/api/v1/market/stocks/{symbol}/history` | Lịch sử cổ phiếu | `HistoricalResponse` |
| GET | `/api/v1/market/crypto` | Top 10 cryptocurrencies | `CryptoListResponse` |
| GET | `/api/v1/market/crypto/{symbol}` | Chi tiết coin | `CryptoResponse` |
| GET | `/api/v1/market/crypto/{symbol}/history` | Lịch sử coin | `HistoricalResponse` |
| GET | `/api/v1/market/news` | Danh sách tin, tìm kiếm, lọc | `NewsListResponse` |
| GET | `/api/v1/market/news/hot` | Tin nổi bật | `HotNewsResponse` |

**Cache Policy**:
- Current prices: TTL 60s, Max Stale Age 5 phút
- Historical data: TTL 5 phút, Max Stale Age 30 phút
- Stale-if-error: Có

### 7.2. Documents API

| Method | Endpoint | Chức năng | Request | Response |
|--------|----------|-----------|---------|----------|
| POST | `/api/v1/documents` | Upload file | `multipart/form-data` | `DocumentResponse` |
| GET | `/api/v1/documents` | Danh sách tài liệu | `?search=&status=` | `DocumentListResponse` |
| GET | `/api/v1/documents/{id}` | Chi tiết tài liệu | - | `DocumentResponse` |
| DELETE | `/api/v1/documents/{id}` | Xóa tài liệu | - | `DeleteResponse` |

### 7.3. Conversations API

| Method | Endpoint | Chức năng |
|--------|----------|-----------|
| GET | `/api/v1/conversations/current` | Lấy conversation duy nhất |
| GET | `/api/v1/conversations/current/messages` | Lấy toàn bộ lịch sử |
| POST | `/api/v1/conversations/current/messages` | Lưu message |
| POST | `/api/v1/conversations/current/reset-context` | Reset context |

### 7.4. Reports API

| Method | Endpoint | Chức năng |
|--------|----------|-----------|
| POST | `/api/v1/reports` | Tạo report/note |
| GET | `/api/v1/reports` | Danh sách, có filter |
| GET | `/api/v1/reports/{id}` | Chi tiết report |
| DELETE | `/api/v1/reports/{id}` | Xóa report |
| GET | `/api/v1/reports/categories` | Danh sách category động |

### 7.5. RAG Internal Contracts

**Backend → RAG**:

```python
# Parse & Chunk
parse_and_chunk(
    file_bytes: bytes,
    file_type: str,
    document_id: str,
) -> list[Chunk]

# Embed & Index
embed_and_index(
    chunks: list[Chunk],
    generation_id: str,
) -> IndexingResult

# Retrieve
retrieve(
    query: str,
    document_ids: list[str],
    generation_id: str,
    top_k: int = 10,
) -> list[RetrievalResult]
```

**RAG → Backend**:
- RAG không gọi Backend trực tiếp
- Backend chịu trách nhiệm lưu chunk content vào `app.db`
- Backend kiểm tra ownership khi hydration

### 7.6. Error Response Schema

```json
{
  "error": {
    "code": "MARKET_DATA_UNAVAILABLE",
    "message": "Gold market data is currently unavailable",
    "details": null
  }
}
```

**Error Codes**:

| Code | HTTP Status | Ý nghĩa |
|------|-------------|---------|
| `INVALID_REQUEST` | 400 | Request không hợp lệ |
| `UNAUTHORIZED` | 401 | Chưa xác thực |
| `FORBIDDEN` | 403 | Không có quyền |
| `NOT_FOUND` | 404 | Không tìm thấy resource |
| `RETRIEVAL_INCONSISTENCY` | 500 | Lỗi consistency giữa index và source |
| `GENERATION_NOT_FOUND` | 404 | Generation không tồn tại |
| `GENERATION_CONFLICT` | 409 | Conflict khi tạo generation |
| `GENERATION_SEALED` | 409 | Generation đã đóng, không nhận ghi mới |
| `INGESTION_FAILED` | 500 | Ingestion thất bại |
| `ARCHIVE_VERIFICATION_FAILED` | 500 | Archive verification thất bại |
| `DOCUMENT_LOCKED` | 409 | Document đang bị khóa (deletion in progress) |

---

## 8. Luồng nghiệp vụ & xử lý bất đồng bộ

### 8.1. Sync vs Async Processing

| Workload | Hướng xử lý | Lý do | Ví dụ |
|----------|-------------|-------|-------|
| CSV parse, validate, preview | **Sync** | Nhanh, không gọi external service | Upload CSV < 5MB |
| TXT/MD parse và chunk | **Sync** | Nhanh, xử lý nội bộ | Parse tài liệu ngắn |
| TXT/MD ingestion có embedding | **Async** | Gọi external API, có thể chậm | Embed 1000 chunks |
| PDF OCR/chunk/embedding | **Async** | Phức tạp, tốn thời gian | PDF 100 trang |
| Anomaly inference nhỏ | **Sync** | Model đã load, inference nhanh | Predict 100 rows |
| Batch anomaly prediction | **Async** | Dữ liệu lớn, tốn thời gian | Predict 100,000 rows |

### 8.2. Document Upload Flow

```mermaid
sequenceDiagram
    participant U as User
    participant FE as Frontend
    participant API as Documents API
    participant DS as DocumentService
    participant FS as FileStorage
    participant DB as app.db
    
    U->>FE: Chọn file
    FE->>API: POST /documents (multipart)
    API->>DS: upload_document(owner_id, filename, content)
    
    DS->>DS: Validate (extension, size, content)
    DS->>FS: save(content, extension)
    FS-->>DS: storage_key
    
    DS->>DB: INSERT document (status=uploaded)
    DS-->>API: Document metadata
    API-->>FE: 201 Created
    FE-->>U: Hiển thị document
```

### 8.3. Ingestion Pipeline Flow

```mermaid
sequenceDiagram
    participant DS as DocumentService
    participant INJ as IngestionService
    participant DB as app.db
    participant RAG as RAG Pipeline
    participant IDX as index.db
    
    DS->>INJ: trigger_ingestion(document_id)
    INJ->>DB: INSERT ingestion_job (status=queued)
    INJ->>DB: UPDATE document (status=processing)
    
    Note over INJ,RAG: Async processing
    INJ->>RAG: parse_and_chunk(file_bytes)
    RAG-->>INJ: list[Chunk]
    
    INJ->>DB: INSERT chunks (content + metadata)
    
    INJ->>RAG: embed_and_index(chunks, generation_id)
    RAG->>IDX: Upsert vectors
    IDX-->>RAG: Success
    RAG-->>INJ: IndexingResult
    
    INJ->>DB: UPDATE job (status=succeeded)
    INJ->>DB: UPDATE document (status=ready)
```

### 8.4. Generation Lifecycle

```mermaid
stateDiagram-v2
    [*] --> BUILDING: Tạo generation mới
    BUILDING --> VALIDATING: Build + Indexing hoàn tất
    BUILDING --> FAILED: Build thất bại
    VALIDATING --> READY: Validation pass
    VALIDATING --> FAILED: Validation fail
    READY --> ACTIVE: Cutover
    ACTIVE --> RETIRED: Có generation mới active
    RETIRED --> ARCHIVING: Hết retention period
    ARCHIVING --> ARCHIVED: Archive thành công
    ARCHIVING --> RETIRED: Archive thất bại (retry)
    ARCHIVED --> [*]: Xóa sau thời gian lưu trữ
    FAILED --> [*]: Cleanup
```

### 8.5. Deletion Workflow

```mermaid
sequenceDiagram
    participant U as User
    participant FE as Frontend
    participant BE as Backend
    participant LOCK as Shared Lock
    participant ARCH as Archive Service
    participant STORAGE as Storage
    participant APP as app.db
    participant IDX as index.db
    
    Note over U,LOCK: Phase 1: Confirmation (ephemeral)
    U->>FE: Click Delete
    FE->>BE: DELETE /documents/{id}
    BE->>LOCK: Acquire temporary lock (60s)
    BE->>BE: Check dependencies
    BE-->>FE: Confirmation required
    FE->>U: Show confirmation dialog
    
    alt User confirms within 60s
        U->>FE: Confirm
        FE->>BE: POST /documents/{id}/confirm-delete
        BE->>BE: Create deletion_operation (persistent)
        BE->>LOCK: Upgrade to execution lock
    else Timeout or Cancel
        BE->>LOCK: Release lock
        BE-->>FE: Deletion cancelled
    end
    
    Note over BE,STORAGE: Phase 2: Archive
    BE->>ARCH: Create archive (staged)
    ARCH->>STORAGE: Upload dataset snapshots
    ARCH->>STORAGE: Upload analysis run results
    ARCH->>ARCH: Compute SHA-256
    ARCH->>STORAGE: Read back archive
    ARCH->>ARCH: Verify SHA-256
    
    alt Verification pass
        ARCH-->>BE: Archive published
        BE->>BE: Update deletion_operation (ARCHIVING → PURGING)
    else Verification fail
        ARCH-->>BE: Archive failed
        BE->>BE: Update deletion_operation (FAILED)
        BE->>LOCK: Release execution lock
        BE-->>FE: Archive failed, document retained
    end
    
    Note over BE,IDX: Phase 3: Purge (step-by-step)
    BE->>BE: Step 1: Fence ingestion
    BE->>IDX: Step 2: Purge RAG vectors (all generations)
    BE->>APP: Step 3: Purge chunks
    BE->>APP: Step 4: Purge analysis runs
    BE->>APP: Step 5: Purge datasets
    BE->>STORAGE: Step 6: Delete source file
    BE->>APP: Step 7: Delete document record
    
    BE->>BE: Update deletion_operation (COMPLETED)
    BE->>LOCK: Release execution lock
    BE-->>FE: Deletion completed
```

---

## 9. Xác thực, phân quyền & bảo mật

### 9.1. Authentication

**AWS Cognito Integration**:
- Frontend nhận JWT token từ Cognito
- Backend verify JWT signature, issuer, audience, expiration
- Extract `user_id` từ token claims
- Không tin `user_id` từ client request body

**Local Development**:
```python
def get_current_user_id() -> str:
    if settings.environment != "local":
        raise HTTPException(status_code=503, detail="Auth not configured")
    return "local-dev-user"
```

### 9.2. Data Isolation

| Module | Dữ liệu | Phân quyền |
|--------|---------|------------|
| **Workspace** | Market data, News | **Public** — tất cả user xem giống nhau |
| **Analyze** | Conversations, Messages, Context Segments | **Private** — mỗi user chỉ thấy của mình |
| **Documents** | Uploaded files, metadata | **Private** — mỗi user chỉ thấy của mình |
| **Reports** | Notes, Reports HTML | **Private** — mỗi user chỉ thấy của mình |
| **Anomaly** | Uploaded datasets, prediction results | **Private** — mỗi user chỉ thấy của mình |
| **Knowledge Space** | Chunks, embeddings, indexes | **Private per user** |

### 9.3. Security Boundary — Retrieval

```mermaid
sequenceDiagram
    participant U as User A
    participant BE as Backend
    participant RAG as RAG
    participant IDX as index.db
    
    U->>BE: Query: "Phân tích rủi ro"
    BE->>BE: Auth → owner_id = "user_A"
    BE->>BE: allowed_document_ids = ["doc_A"]
    
    BE->>RAG: retrieve(query, ["doc_A"])
    RAG->>IDX: search(query_vector, ["doc_A"], model, dim)
    Note over IDX: Chỉ tìm trong doc_A<br/>Bỏ qua doc_B
    IDX-->>RAG: [chunk_A001, chunk_A042, chunk_A087]
    RAG-->>BE: RetrievalResult[]
    
    BE->>BE: Hydrate content từ app.db
    BE->>BE: Verify ownership
    BE-->>U: Context (chỉ từ doc_A)
```

**Nguyên tắc**:
- `document_ids=[]` trả về `[]`, KHÔNG phải "search all"
- Backend quyết định scope, Retrieval chỉ thực thi
- Ownership check ở cả Retrieval và Hydration

### 9.4. Security Checks

| Tầng | Kiểm tra | Ví dụ |
|------|----------|-------|
| **API** | Authentication | JWT token hợp lệ? |
| **Service** | Authorization | User có quyền truy cập document này? |
| **Repository** | Ownership | `WHERE owner_id = ?` |
| **Retrieval** | Scope | Chỉ tìm trong `allowed_document_ids` |
| **Hydration** | Re-verify | Kiểm tra lại ownership khi lấy content |
| **Generation** | Generation ID | Chỉ tìm trong generation được chỉ định |

---

## 10. Kiểm thử & hướng dẫn phát triển local

### 10.1. Test Structure

```
src/
├── backend/
│   └── tests/
│       ├── test_document_service.py
│       ├── test_documents_api.py
│       ├── test_report_service.py
│       ├── test_reports_api.py
│       ├── test_conversation_service.py
│       ├── test_conversations_api.py
│       ├── test_knowledge_repositories.py
│       └── test_rag_control_plane_migrations.py
│
└── rag/
    └── tests/
        ├── test_chunking_foundation.py
        ├── test_structure_aware.py
        ├── test_semantic_splitter.py
        ├── test_embedding_service.py
        ├── test_indexing.py
        ├── test_retrieval.py
        └── test_generation.py
```

### 10.2. Running Tests

**Backend tests**:
```bash
cd src/backend
$env:PYTHONPATH = "src/backend"
python -m pytest -q
```

**RAG tests**:
```bash
cd src/rag
$env:PYTHONPATH = "src"
python -m pytest -q
```

**All tests**:
```bash
cd src
$env:PYTHONPATH = "src"
python -m pytest backend/tests rag/tests -q
```

### 10.3. Test Coverage

| Test Suite | Tests | Coverage |
|------------|-------|----------|
| Backend tests | 138 | Documents, Reports, Conversations, Market APIs, Generation Control Plane |
| RAG tests | 155 | Chunking, Embedding, Indexing, Retrieval, Generation Registry |
| **Total** | **293** | MVP foundation + Generation lifecycle hoàn thành |

### 10.4. Local Development Setup

**Prerequisites**:
- Python 3.12+
- Node.js 22+
- npm 10+

**Backend setup**:
```bash
cd src/backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn app:app --reload --host 127.0.0.1 --port 8000
```

**Frontend setup**:
```bash
cd src/frontend
npm install
npm run dev
```

**Environment variables** (`.env`):
```bash
# Backend
DATABASE_PATH=src/backend/data/app.db
ENVIRONMENT=local

# Embedding
EMBEDDING_PROVIDER=nvidia
EMBEDDING_MODEL_NAME=nvidia/nemotron-3.5-embed-1b
EMBEDDING_API_KEY=your_api_key_here
EMBEDDING_BASE_URL=https://integrate.api.nvidia.com/v1
EMBEDDING_DIMENSION=2048
EMBEDDING_BATCH_SIZE=32
EMBEDDING_TIMEOUT_SECONDS=30
EMBEDDING_MAX_RETRIES=2

# RAG
RAG_INDEX_DB_PATH=src/rag/data/index.db
RAG_RETIRED_INDEX_RETENTION_DAYS=7
RAG_ARCHIVE_BACKEND=local
RAG_ARCHIVE_LOCAL_PATH=src/rag/data/archive
```

### 10.5. Database Management

**Initialize databases**:
```python
from core.database import init_db
from rag.indexing.store import SQLiteIndexStore

# Backend database
init_db()

# RAG index database
store = SQLiteIndexStore()
```

**Check schema**:
```bash
sqlite3 src/backend/data/app.db ".schema"
sqlite3 src/rag/data/index.db ".schema"
```

**Backup before migration**:
```bash
cp src/backend/data/app.db src/backend/data/app.db.backup
cp src/rag/data/index.db src/rag/data/index.db.backup
```

---

## 11. Lịch sử cập nhật

| Phiên bản | Ngày | Thay đổi |
|-----------|------|----------|
| v1.0 | 07/12/2026 | Tài liệu requirement ban đầu, tổng hợp từ quá trình phát triển |
| v2.0 | 11/12/2026 | Cập nhật RAG Pipeline hoàn chỉnh: Chunking, Embedding, Indexing, Retrieval. Thêm FR-07, Two-Database Architecture, Testing Status |
| v3.0 | 14/12/2026 | Bổ sung Generation Registry, Backend Control Plane, Deletion Workflow, Archive Storage. Cập nhật toàn bộ kiến trúc Backend ↔ RAG boundary |

---

## Phụ lục A: Glossary

| Thuật ngữ | Định nghĩa |
|-----------|------------|
| **Artifact** | Kết quả có thể lưu trữ (Note hoặc Report HTML) |
| **Chunk** | Đoạn nội dung được trích xuất từ Document, phục vụ retrieval |
| **Context Segment** | Phân chia ngữ cảnh làm việc trong conversation |
| **Control Plane** | Tầng quản lý lifecycle, quyết định generation nào active |
| **Data Plane** | Tầng quản lý physical index, thực thi indexing/retrieval |
| **EmbeddedChunk** | Chunk đã được embed thành vector |
| **Generation** | Một phiên bản của vector index, có thể là physical (RAG) hoặc logical (Backend) |
| **Generation Registry** | Cơ chế của RAG để quản lý physical generation (OPEN/SEALED) |
| **Hydration** | Quá trình lấy nội dung chunk từ `app.db` sau khi retrieval |
| **Idempotent** | Thao tác có thể chạy lại nhiều lần mà không thay đổi kết quả |
| **Operation Identity** | Cơ chế phân biệt retry cùng yêu cầu và yêu cầu mới |
| **ParsedBlock** | Đơn vị cấu trúc logic của tài liệu sau khi parse |
| **RetrievalResult** | Kết quả retrieval (chunk_id, score, metadata - KHÔNG có text) |
| **Summary Carryover** | Bản tóm tắt ngắn từ context cũ chuyển sang STM mới |
| **Stale-if-error** | Chính sách trả dữ liệu cũ khi provider lỗi |
| **Tool Wrapper** | Lớp trung gian kết nối Agent với Backend API |
| **Two-Database Architecture** | Kiến trúc tách Backend (`app.db`) và RAG (`index.db`) |
| **Blue-Green Rebuild** | Tạo index mới độc lập, build và kiểm tra trước khi chuyển sang sử dụng |

---

## Phụ lục B: Decision Log

| Ngày | Quyết định | Lý do |
|------|-----------|-------|
| 04/12/2026 | Documents là shared storage | Tránh duplicate, đảm bảo consistency |
| 05/12/2026 | Two-database architecture | Tách biệt responsibility, dễ backup/rebuild |
| 06/12/2026 | Sync/Async theo workload | Tối ưu performance và user experience |
| 07/12/2026 | Single conversation + Reset Context | Đơn giản hóa UX, giữ lịch sử đầy đủ |
| 08/12/2026 | Generation lifecycle | Hỗ trợ model migration an toàn |
| 09/12/2026 | Blue-green rebuild | Zero-downtime migration |
| 10/12/2026 | Document-level recovery | Tối ưu resource, không rebuild toàn bộ |
| 11/12/2026 | Artifact versioning | Traceability, rollback capability |
| 12/12/2026 | Generation Registry (RAG) | Phân biệt physical generation với logical generation |
| 12/12/2026 | Backend Control Plane | Backend sở hữu lifecycle, RAG sở hữu physical index |
| 12/12/2026 | Composite PK (generation_id, chunk_id) | Cho phép cùng chunk tồn tại ở nhiều generation |
| 12/12/2026 | Idempotent creation với Operation Identity | Retry an toàn, tránh tạo generation trùng |
| 12/12/2026 | OPEN/SEALED lifecycle (RAG) | Đơn giản hóa, Backend quyết định active |
| 12/12/2026 | A-Primary/B-Shadow migration | Không ảnh hưởng production khi build generation mới |
| 12/12/2026 | Atomic cutover | Không có thời điểm mất generation đang phục vụ |
| 12/12/2026 | One active embedding model per index | Tránh trộn vector từ nhiều embedding space |
| 12/12/2026 | Model rotation giữa attempts | Không fallback trong 1 attempt, giữ consistency |
| 12/12/2026 | Explicit recovery attempt | Không auto-retry, kiểm soát chi phí và debug |
| 12/12/2026 | Archive ZIP + metadata | Tách vòng đời vector data khỏi vòng đời quản lý |
| 12/12/2026 | Restore tạo namespace mới | Không sửa archive gốc, dễ audit |
| 12/12/2026 | Shared lock mechanism | Bảo vệ concurrency trong multi-worker |
| 12/12/2026 | Fail-closed consistency | Từ chối trả kết quả khi phát hiện inconsistency |
| 13/12/2026 | Deletion workflow với staged archive | Archive trước khi purge, verify trước khi xóa |
| 13/12/2026 | Confirmation dialog với timeout | User xác nhận trước khi xóa, tránh mất dữ liệu |

---

**Kết thúc tài liệu**