"""
app/routes/models_usage.py
Approved LLM model catalog and user/guest usage & quota endpoints.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.models_config import get_default_model_id, list_approved_models
from app.dependencies.auth import require_actor
from app.services.usage_service import get_usage_summary
from database.engine import get_db
from database.models import GuestSession, User

router = APIRouter(tags=["models-usage"])


@router.get("/models")
def get_models(
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    """Return administrator-approved models and caller eligibility."""
    user, _ = actor
    is_guest = user is None
    return {
        "models": list_approved_models(is_guest=is_guest),
        "default_model_id": get_default_model_id(is_guest=is_guest),
    }


@router.get("/usage")
def get_usage(
    db: Session = Depends(get_db),
    actor: tuple[User | None, GuestSession | None] = Depends(require_actor),
):
    """Return application-level usage, quotas, and per-model breakdown for the caller."""
    user, guest = actor
    return get_usage_summary(db, user=user, guest=guest)
