from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes.health import router as health_router


app = FastAPI(
    title="Financial Analysis API",
    description="Backend API for the Financial Analysis platform",
    version="0.1.0",
)

# Allow the local React frontend to communicate with the backend.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router, prefix="/api/v1")


@app.get("/")
async def root():
    return {
        "message": "Financial Analysis API is running",
        "docs": "/docs",
    }