"""
app/services/usage_service.py
Atomic application quota enforcement, per-request token/cost accounting,
and optional OpenRouter account-level info (clearly separated from user quotas).
"""
import logging
import os
from datetime import datetime, timezone

import requests
from fastapi import HTTPException, status
from sqlalchemy import case, func, update
from sqlalchemy.orm import Session

from app.core.models_config import (
    ApprovedModel,
    get_guest_free_limit,
    get_user_free_limit,
    get_user_paid_budget,
)
from database.models import GuestSession, UsageRecord, User
from rag.config import OPENROUTER_API_KEY

logger = logging.getLogger(__name__)


def check_and_reserve_quota(
    db: Session,
    *,
    user: User | None,
    guest: GuestSession | None,
    model_info: ApprovedModel,
) -> None:
    """
    Atomically verify and reserve quota using conditional UPDATE statements
    so concurrent requests cannot exceed configured limits.
    """
    if guest is not None:
        limit = get_guest_free_limit()
        res = db.execute(
            update(GuestSession)
            .where(GuestSession.id == guest.id, GuestSession.requests_used < limit)
            .values(requests_used=GuestSession.requests_used + 1)
        )
        db.commit()
        if res.rowcount == 0:
            exp = guest.expires_at
            reset_hint = exp.isoformat() if exp else "when a new session starts"
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Guest free request limit ({limit}) reached for this session. "
                    f"Session expires at {reset_hint}, or sign in for higher quotas."
                ),
            )
        return

    if user is not None:
        if model_info.is_free:
            limit = get_user_free_limit()
            res = db.execute(
                update(User)
                .where(User.id == user.id, User.free_requests_used < limit)
                .values(free_requests_used=User.free_requests_used + 1)
            )
            db.commit()
            if res.rowcount == 0:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Free-model request limit ({limit}) reached for your account.",
                )
        else:
            budget = get_user_paid_budget()
            res = db.execute(
                update(User)
                .where(User.id == user.id, User.paid_spend_usd < budget)
                .values(updated_at=datetime.now(timezone.utc))
            )
            db.commit()
            if res.rowcount == 0:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Paid model budget (${budget:.2f}) exhausted. Switch to a free model or contact an admin.",
                )


def release_quota_reservation(
    db: Session,
    *,
    user: User | None,
    guest: GuestSession | None,
    model_info: ApprovedModel,
) -> None:
    """Release a previously reserved request slot when the LLM was not called or failed."""
    if guest is not None:
        db.execute(
            update(GuestSession)
            .where(GuestSession.id == guest.id)
            .values(
                requests_used=case(
                    (GuestSession.requests_used > 0, GuestSession.requests_used - 1),
                    else_=0,
                )
            )
        )
        db.commit()
        return

    if user is not None and model_info.is_free:
        db.execute(
            update(User)
            .where(User.id == user.id)
            .values(
                free_requests_used=case(
                    (User.free_requests_used > 0, User.free_requests_used - 1),
                    else_=0,
                )
            )
        )
        db.commit()


def record_usage(
    db: Session,
    *,
    user: User | None,
    guest: GuestSession | None,
    model_info: ApprovedModel,
    usage_data: dict | None,
    call_status: str,
    error_code: str | None = None,
) -> UsageRecord:
    """Persist a UsageRecord and update paid spend if applicable."""
    raw = usage_data or {}
    in_tok = int(raw.get("prompt_tokens") or 0)
    out_tok = int(raw.get("completion_tokens") or 0)
    tot_tok = int(raw.get("total_tokens") or (in_tok + out_tok))

    provider_cost = raw.get("cost")
    if provider_cost is not None:
        cost = float(provider_cost)
        cost_source = "provider"
    else:
        cost = round(
            (in_tok * model_info.input_price_per_token)
            + (out_tok * model_info.output_price_per_token),
            8,
        )
        cost_source = "estimated"

    rec = UsageRecord(
        owner_id=user.id if user else None,
        guest_session_id=guest.id if guest else None,
        model_id=model_info.id,
        pricing_tier="free" if model_info.is_free else "paid",
        input_tokens=in_tok,
        output_tokens=out_tok,
        total_tokens=tot_tok,
        estimated_cost=cost,
        cost_source=cost_source,
        status=call_status,
        error_code=error_code,
    )
    db.add(rec)

    if user is not None and not model_info.is_free and cost > 0:
        db.execute(
            update(User)
            .where(User.id == user.id)
            .values(paid_spend_usd=User.paid_spend_usd + cost)
        )

    db.commit()
    db.refresh(rec)
    return rec


def _fetch_openrouter_account_info() -> dict | None:
    """
    Fetch OpenRouter account-level key info from GET /api/v1/key if available.
    Clearly labeled account-level; never represents an individual user's quota.
    """
    if not OPENROUTER_API_KEY or os.getenv("DISABLE_OPENROUTER_KEY_CHECK", "false").lower() == "true":
        return None
    try:
        resp = requests.get(
            "https://openrouter.ai/api/v1/key",
            headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}"},
            timeout=5,
        )
        if resp.status_code != 200:
            return None
        data = resp.json().get("data") or {}
        free_daily = data.get("free_model_daily_requests") or {}
        return {
            "label": data.get("label"),
            "usage_usd": data.get("usage"),
            "limit_usd": data.get("limit"),
            "is_free_tier": data.get("is_free_tier"),
            "free_daily_used": free_daily.get("used"),
            "free_daily_limit": free_daily.get("limit"),
            "free_daily_remaining": free_daily.get("remaining"),
        }
    except Exception:
        return None


def get_usage_summary(
    db: Session,
    *,
    user: User | None,
    guest: GuestSession | None,
) -> dict:
    """Return usage summary, per-model breakdown, recent history, and quota limits."""
    if guest is not None:
        fresh_guest = db.get(GuestSession, guest.id) or guest
        db.refresh(fresh_guest)
        used = int(fresh_guest.requests_used)
        limit = get_guest_free_limit()
        flt = UsageRecord.guest_session_id == guest.id
        actor_type = "guest"
        paid_spend = 0.0
        paid_budget = 0.0
        reset_info = fresh_guest.expires_at.isoformat() if fresh_guest.expires_at else None
    elif user is not None:
        fresh_user = db.get(User, user.id) or user
        db.refresh(fresh_user)
        used = int(fresh_user.free_requests_used)
        limit = get_user_free_limit()
        flt = UsageRecord.owner_id == user.id
        actor_type = "user"
        paid_spend = round(float(fresh_user.paid_spend_usd), 6)
        paid_budget = get_user_paid_budget()
        reset_info = None
    else:
        raise HTTPException(status_code=401, detail="Authentication required.")

    rows = (
        db.query(
            UsageRecord.model_id,
            UsageRecord.pricing_tier,
            func.count(UsageRecord.id).label("requests"),
            func.coalesce(func.sum(UsageRecord.input_tokens), 0).label("input_tokens"),
            func.coalesce(func.sum(UsageRecord.output_tokens), 0).label("output_tokens"),
            func.coalesce(func.sum(UsageRecord.total_tokens), 0).label("total_tokens"),
            func.coalesce(func.sum(UsageRecord.estimated_cost), 0.0).label("cost"),
        )
        .filter(flt, UsageRecord.status == "success")
        .group_by(UsageRecord.model_id, UsageRecord.pricing_tier)
        .all()
    )

    by_model = [
        {
            "model_id": r.model_id,
            "pricing_tier": r.pricing_tier,
            "requests": int(r.requests),
            "input_tokens": int(r.input_tokens),
            "output_tokens": int(r.output_tokens),
            "total_tokens": int(r.total_tokens),
            "estimated_cost": round(float(r.cost), 6),
        }
        for r in rows
    ]

    recent = (
        db.query(UsageRecord)
        .filter(flt)
        .order_by(UsageRecord.created_at.desc(), UsageRecord.id.desc())
        .limit(25)
        .all()
    )
    history = [
        {
            "id": h.id,
            "model_id": h.model_id,
            "pricing_tier": h.pricing_tier,
            "input_tokens": h.input_tokens,
            "output_tokens": h.output_tokens,
            "total_tokens": h.total_tokens,
            "estimated_cost": round(float(h.estimated_cost), 6),
            "cost_source": h.cost_source,
            "status": h.status,
            "error_code": h.error_code,
            "created_at": h.created_at.isoformat(),
        }
        for h in recent
    ]

    total_tokens = sum(m["total_tokens"] for m in by_model)
    or_info = _fetch_openrouter_account_info()

    effective_limit = limit
    effective_remaining = max(0, limit - used)
    if or_info:
        if or_info.get("free_daily_limit") is not None:
            effective_limit = min(effective_limit, int(or_info["free_daily_limit"]))
            effective_remaining = max(0, effective_limit - used)
        if or_info.get("free_daily_remaining") is not None:
            effective_remaining = min(effective_remaining, max(0, int(or_info["free_daily_remaining"])))

    return {
        "actor_type": actor_type,
        "requests_used": used,
        "requests_limit": effective_limit,
        "requests_remaining": effective_remaining,
        "paid_spend_usd": paid_spend,
        "paid_budget_usd": paid_budget,
        "total_tokens": total_tokens,
        "by_model": by_model,
        "history": history,
        "reset_at": reset_info,
        "openrouter_account": or_info if user is not None else None,
    }
