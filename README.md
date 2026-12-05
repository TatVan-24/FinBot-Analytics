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
