# Financial Analysis Platform

<div align="center">

**AI-Powered Financial Research & Analysis Platform**

[![React](https://img.shields.io/badge/React-19.3.1-61DAFB?style=flat-square&logo=react&logoColor=white)](https://reactjs.org/)
[![Vite](https://img.shields.io/badge/Vite-8.4.0-646CFF?style=flat-square&logo=vite&logoColor=white)](https://vitejs.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115.0-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![AWS](https://img.shields.io/badge/AWS-Cloud-FF9900?style=flat-square&logo=amazon-aws&logoColor=white)](https://aws.amazon.com/)
[![Status](https://img.shields.io/badge/Status-Day%201%20Complete-brightgreen?style=flat-square)]()

</div>

---

## 📋 Overview

Financial Analysis Platform là một ứng dụng web tích hợp AI Agent để nghiên cứu và phân tích tài chính. Hệ thống cho phép người dùng:

- **Theo dõi thị trường tài chính** (vàng, chứng khoán, crypto) với dữ liệu cập nhật
- **Phân tích tài liệu** thông qua AI Agent với khả năng RAG (Retrieval-Augmented Generation)
- **Phát hiện bất thường** trong dữ liệu tài chính bằng Machine Learning
- **Tạo báo cáo tự động** với citations và sources rõ ràng
- **Quản lý tài liệu** và nguồn dữ liệu tập trung

### 🎯 Mục tiêu dự án

Xây dựng một nền tảng research agent hoàn chỉnh trong **8 tuần** (deadline: trước Tết Âm Lịch 2026), tập trung vào:

1. **Học AI Agent từ cốt lõi**: Tự thiết kế Agent orchestration trước khi dùng framework
2. **Ứng dụng RAG thực tế**: Phân tích báo cáo tài chính với citations
3. **Machine Learning thực chiến**: Train model anomaly detection trên Kaggle
4. **Cloud-native architecture**: Deploy trên AWS với Docker
5. **Production-ready**: Authentication, async processing, error handling

---

## ✨ Features & Current Status

### ✅ Completed (Day 1 - Foundation)

| Module | Status | Description |
|--------|--------|-------------|
| **Frontend Shell** | ✅ Complete | React + Vite, responsive layout, Light/Dark theme |
| **Backend API** | ✅ Complete | FastAPI skeleton, health check, CORS configured |
| **Workspace** | ✅ UI Ready | Market overview, news banner, watchlist, trends |
| **Analyze** | ✅ UI Ready | Chat interface, artifact workspace preview |
| **Anomaly Detection** | ✅ UI Ready | Chat-based workflow, CSV preview, confirmation |
| **Reports** | ✅ UI Ready | List view, search/filter, preview, download |
| **Documents** | ✅ UI Ready | Upload, metadata, status tracking, preview |
| **Integration** | ✅ Complete | Frontend ↔ Backend connection, status indicator |

### 🚧 In Progress

- [ ] AWS Infrastructure (Cognito, S3, DynamoDB)
- [ ] Authentication flow
- [ ] Document upload & parsing
- [ ] RAG pipeline integration

### 📅 Planned

- [ ] Agent orchestration (self-built)
- [ ] Anomaly detection model training
- [ ] News API integration
- [ ] Docker containerization
- [ ] AWS deployment

---

## 🛠 Tech Stack

### Frontend
- **React 19.3.1** - UI library
- **Vite 8.4.0** - Build tool & dev server
- **CSS Custom Properties** - Design tokens & theming
- **ESLint** - Code quality

### Backend
- **FastAPI** - Async API framework
- **Pydantic** - Data validation
- **Uvicorn** - ASGI server

### Infrastructure (Planned)
- **AWS Cognito** - Authentication
- **AWS S3** - Document storage
- **AWS DynamoDB** - Metadata & state
- **AWS SQS** - Async job processing
- **Docker** - Containerization
- **Terraform** - Infrastructure as Code

### AI/ML (Planned)
- **LlamaIndex** - RAG orchestration
- **Qdrant/FAISS** - Vector database
- **Scikit-learn/XGBoost** - Anomaly detection
- **LangGraph** - Agent orchestration (after self-built phase)

---

## 🏗 Architecture
```
Financial Analysis/
├── architecture
├── backup_before_finbot_ui
│   └── src
│       └── frontend
│           ├── public
│           │   └── favicon.svg
│           ├── src
│           │   ├── pages
│           │   │   └── Analyze
│           │   │       └── Analyze.jsx
│           │   ├── App.css
│           │   ├── App.jsx
│           │   └── index.css
│           └── index.html
├── infrastructure
├── src
│   ├── agent
│   ├── backend
│   │   ├── api
│   │   │   ├── dependencies
│   │   │   │   ├── __init__.py
│   │   │   │   └── auth.py
│   │   │   ├── routes
│   │   │   │   ├── __init__.py
│   │   │   │   ├── conversations.py
│   │   │   │   ├── documents.py
│   │   │   │   ├── health.py
│   │   │   │   ├── market.py
│   │   │   │   └── reports.py
│   │   │   ├── __init__.py
│   │   │   └── router.py
│   │   ├── core
│   │   │   ├── __init__.py
│   │   │   ├── config.py
│   │   │   ├── database.py
│   │   │   ├── exceptions.py
│   │   │   └── logging.py
│   │   ├── repositories
│   │   │   ├── __init__.py
│   │   │   ├── analysis_run_repository.py
│   │   │   ├── artifact_repository.py
│   │   │   ├── artifact_version_repository.py
│   │   │   ├── chunk_repository.py
│   │   │   ├── conversation_repository.py
│   │   │   ├── dataset_repository.py
│   │   │   ├── document_repository.py
│   │   │   ├── ingestion_job_repository.py
│   │   │   └── message_repository.py
│   │   ├── schemas
│   │   │   ├── conversations
│   │   │   │   └── conversation.py
│   │   │   ├── documents
│   │   │   │   ├── __init__.py
│   │   │   │   └── document.py
│   │   │   ├── market
│   │   │   │   ├── __init__.py
│   │   │   │   ├── crypto.py
│   │   │   │   ├── gold.py
│   │   │   │   ├── news.py
│   │   │   │   └── stocks.py
│   │   │   ├── reports
│   │   │   │   └── report.py
│   │   │   ├── __init__.py
│   │   │   └── common.py
│   │   ├── services
│   │   │   ├── artifacts
│   │   │   │   ├── __init__.py
│   │   │   │   └── service.py
│   │   │   ├── conversations
│   │   │   │   ├── conversation.py
│   │   │   │   └── service.py
│   │   │   ├── documents
│   │   │   │   ├── __init__.py
│   │   │   │   └── service.py
│   │   │   ├── market
│   │   │   │   ├── __init__.py
│   │   │   │   ├── cache.py
│   │   │   │   ├── history.py
│   │   │   │   ├── mock_provider.py
│   │   │   │   ├── provider.py
│   │   │   │   └── service.py
│   │   │   ├── reports
│   │   │   └── __init__.py
│   │   ├── tests
│   │   │   ├── __init__.py
│   │   │   ├── test_artifact_repository.py
│   │   │   ├── test_artifact_service.py
│   │   │   ├── test_conversation_service.py
│   │   │   ├── test_conversations_api.py
│   │   │   ├── test_document_repository.py
│   │   │   ├── test_document_service_integration.py
│   │   │   ├── test_document_service.py
│   │   │   ├── test_documents_api.py
│   │   │   ├── test_knowledge_repositories.py
│   │   │   ├── test_local_file_storage.py
│   │   │   ├── test_market_api.py
│   │   │   ├── test_market_cache.py
│   │   │   ├── test_market_service_cache.py
│   │   │   └── test_reports_api.py
│   │   ├── __init__.py
│   │   ├── app.py
│   │   └── requirements.txt
│   ├── frontend
│   │   ├── public
│   │   │   ├── favicon.svg
│   │   │   └── icons.svg
│   │   ├── src
│   │   │   ├── assets
│   │   │   │   ├── hero.png
│   │   │   │   ├── react.svg
│   │   │   │   └── vite.svg
│   │   │   ├── components
│   │   │   │   └── BackendStatus.jsx
│   │   │   ├── pages
│   │   │   │   ├── Analyze
│   │   │   │   │   ├── Analyze.css
│   │   │   │   │   └── Analyze.jsx
│   │   │   │   ├── Anomaly
│   │   │   │   │   ├── Anomaly.css
│   │   │   │   │   └── Anomaly.jsx
│   │   │   │   ├── Documents
│   │   │   │   │   ├── Documents.css
│   │   │   │   │   └── Documents.jsx
│   │   │   │   ├── Reports
│   │   │   │   │   ├── Reports.css
│   │   │   │   │   └── Reports.jsx
│   │   │   │   └── Workspace
│   │   │   │       ├── MarketNews.css
│   │   │   │       ├── MarketNews.jsx
│   │   │   │       ├── MarketTrends.css
│   │   │   │       ├── MarketTrends.jsx
│   │   │   │       ├── Watchlist.css
│   │   │   │       ├── Watchlist.jsx
│   │   │   │       ├── Workspace.css
│   │   │   │       └── Workspace.jsx
│   │   │   ├── services
│   │   │   │   └── api.js
│   │   │   ├── App.css
│   │   │   ├── App.jsx
│   │   │   ├── index.css
│   │   │   └── main.jsx
│   │   ├── .env.development
│   │   ├── .gitignore
│   │   ├── eslint.config.js
│   │   ├── index.html
│   │   ├── package-lock.json
│   │   ├── package.json
│   │   ├── README.md
│   │   └── vite.config.js
│   ├── models
│   └── rag
├── .env
├── .gitignore
├── financial-analysis-single-conversation-reset-context.zip
├── FinBot_Analytics_Aurora_Glass_v1.zip
└── README.md
```
## Database and storage environment selection

Backend and RAG resolve persistent resource paths from the same `DB_ENV` setting
in the repository-root `.env` file (or process environment):

| `DB_ENV` | Backend DB | RAG DB | Storage |
|---|---|---|---|
| `local` | `src/backend/data/app.db` | `src/rag/data/index.db` | `src/backend/storage/` |
| `prod` | `src/backend/data/prod_app.db` | `src/rag/data/prod_index.db` | `src/backend/prod_storage/` |
| `test` | `src/backend/data/test_app.db` | `src/rag/data/test_index.db` | `src/backend/test_storage/` |

Set `DB_ENV=local` for development and `DB_ENV=prod` in the product runtime.
When `ENVIRONMENT` is not explicitly supplied, the backend runtime mode follows
`DB_ENV` (so product DB selection does not accidentally retain local auth mode).
The test suites force `DB_ENV=test`, then override database and storage paths with
per-test temporary directories. Tests also reject direct SQLite connections to
both local and product databases. Do not point tests at either persistent
runtime environment.

The environment selector changes resource locations only; it does not copy,
clean, migrate, or otherwise transform existing database contents. Existing
`app.db` and `index.db` remain the local datasets. Product databases are created
independently when the product runtime initializes its schema.
