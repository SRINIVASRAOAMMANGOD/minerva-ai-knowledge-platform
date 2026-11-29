"""
app/core/models_config.py
Centralized administrator-approved LLM model catalog and quota configuration.
Verified against OpenRouter /api/v1/models.
"""
import os
from dataclasses import dataclass

from fastapi import HTTPException, status


@dataclass(frozen=True)
class ApprovedModel:
    id: str
    display_name: str
    description: str
    category: str          # "free" | "balanced" | "premium"
    is_free: bool
    enabled: bool
    input_price_per_token: float
    output_price_per_token: float
    guest_allowed: bool
    user_allowed: bool


APPROVED_MODELS: tuple[ApprovedModel, ...] = (
    ApprovedModel(
        id="nvidia/nemotron-3.5-lightning:free",
        display_name="NVIDIA Nemotron 3.5 Lightning (Free)",
        description="Fast free-tier reasoning and Q&A model.",
        category="free",
        is_free=True,
        enabled=True,
        input_price_per_token=0.0,
        output_price_per_token=0.0,
        guest_allowed=True,
        user_allowed=True,
    ),
    ApprovedModel(
        id="google/gemini-2.5-flash-lite",
        display_name="Google Gemini 2.5 Flash Lite",
        description="Balanced speed, quality, and low per-token cost.",
        category="balanced",
        is_free=False,
        enabled=True,
        input_price_per_token=0.0000001,
        output_price_per_token=0.0000004,
        guest_allowed=False,
        user_allowed=True,
    ),
    ApprovedModel(
        id="anthropic/claude-sonnet-4.6",
        display_name="Anthropic Claude Sonnet 4.6",
        description="High-accuracy premium model for complex synthesis.",
        category="premium",
        is_free=False,
        enabled=True,
        input_price_per_token=0.000003,
        output_price_per_token=0.000015,
        guest_allowed=False,
        user_allowed=True,
    ),
)

_MODEL_MAP: dict[str, ApprovedModel] = {m.id: m for m in APPROVED_MODELS}
DEFAULT_FREE_MODEL_ID = "nvidia/nemotron-3.5-lightning:free"


def get_guest_free_limit() -> int:
    return int(os.getenv("GUEST_FREE_REQUEST_LIMIT", "20"))


def get_user_free_limit() -> int:
    return int(os.getenv("USER_FREE_REQUEST_LIMIT", "100"))


def get_user_paid_budget() -> float:
    return float(os.getenv("USER_PAID_REQUEST_BUDGET", "5.0"))


def is_guest_paid_enabled() -> bool:
    return os.getenv("ENABLE_GUEST_PAID_MODELS", "false").strip().lower() == "true"


def get_default_model_id(*, is_guest: bool) -> str:
    if is_guest:
        return DEFAULT_FREE_MODEL_ID
    configured = os.getenv("OPENROUTER_MODEL", "google/gemini-2.5-flash-lite").strip()
    if configured in _MODEL_MAP and _MODEL_MAP[configured].enabled:
        return configured
    return DEFAULT_FREE_MODEL_ID


def list_approved_models(*, is_guest: bool) -> list[dict]:
    guest_paid = is_guest_paid_enabled()
    items: list[dict] = []
    for m in APPROVED_MODELS:
        if not m.enabled:
            continue
        eligible = (m.guest_allowed or (not m.is_free and guest_paid)) if is_guest else m.user_allowed
        items.append(
            {
                "id": m.id,
                "display_name": m.display_name,
                "description": m.description,
                "category": m.category,
                "is_free": m.is_free,
                "enabled": m.enabled,
                "eligible": eligible,
                "input_price_per_1m": round(m.input_price_per_token * 1_000_000, 4),
                "output_price_per_1m": round(m.output_price_per_token * 1_000_000, 4),
            }
        )
    return items


def validate_model_selection(model_id: str | None, *, is_guest: bool) -> ApprovedModel:
    """Validate requested model against the admin-approved catalog and caller eligibility."""
    target_id = (model_id or get_default_model_id(is_guest=is_guest)).strip()
    model = _MODEL_MAP.get(target_id)
    if not model or not model.enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Model '{target_id}' is not in the approved model catalog.",
        )

    if is_guest:
        allowed = model.guest_allowed or (not model.is_free and is_guest_paid_enabled())
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Guest sessions only have access to approved free models. Please sign in to use paid models.",
            )
    elif not model.user_allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You do not have access to model '{target_id}'.",
        )

    return model
