from fastapi import HTTPException

from core.config import get_settings


def get_current_user_id() -> str:
    settings = get_settings()

    if settings.environment != "local":
        raise HTTPException(
            status_code=503,
            detail="Authentication is not configured.",
        )

    return "local-dev-user"