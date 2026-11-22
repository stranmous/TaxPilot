from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.copilot.llm_client import CopilotLLMError
from app.copilot.pii_redactor import PIILeakPreventedError
from app.copilot.service import CopilotAskRequest, CopilotAskResponse, ask_copilot
from app.core.config import get_settings
from app.db.models import CopilotMessage, CopilotSession, User
from app.db.session import get_db
from app.security.auth import get_current_user
from app.tax_engine.rules import RULES_BY_TAX_YEAR

router = APIRouter(prefix="/copilot", tags=["copilot"])


class CopilotSessionOut(BaseModel):
    id: str
    tax_year: int
    title: str
    created_at: datetime


class CopilotMessageOut(BaseModel):
    id: str
    role: str
    content: str
    citations: list[dict[str, Any]]
    pii_redactions_count: int
    created_at: datetime


@router.post("/ask", response_model=CopilotAskResponse)
def copilot_ask_endpoint(
    payload: CopilotAskRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CopilotAskResponse:
    if payload.tax_year not in RULES_BY_TAX_YEAR:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported tax year {payload.tax_year}. Supported: {sorted(RULES_BY_TAX_YEAR)}.",
        )
    llm_override = getattr(request.app.state, "copilot_llm_override", None)
    try:
        return ask_copilot(db, user=current_user, req=payload, llm_override=llm_override)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PIILeakPreventedError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc
    except CopilotLLMError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@router.get("/sessions", response_model=list[CopilotSessionOut])
def list_copilot_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CopilotSessionOut]:
    rows = (
        db.execute(
            select(CopilotSession)
            .where(CopilotSession.user_id == current_user.id)
            .order_by(CopilotSession.created_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    return [
        CopilotSessionOut(
            id=r.id,
            tax_year=r.tax_year,
            title=r.title,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/sessions/{session_id}/messages", response_model=list[CopilotMessageOut])
def list_session_messages(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CopilotMessageOut]:
    session = db.execute(
        select(CopilotSession).where(
            CopilotSession.id == session_id,
            CopilotSession.user_id == current_user.id,
        )
    ).scalar_one_or_none()
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Copilot session not found.")

    msgs = (
        db.execute(
            select(CopilotMessage)
            .where(CopilotMessage.session_id == session.id)
            .order_by(CopilotMessage.created_at.asc())
        )
        .scalars()
        .all()
    )
    return [
        CopilotMessageOut(
            id=m.id,
            role=m.role,
            content=m.content,
            citations=list(m.citations_json or []),
            pii_redactions_count=m.pii_redactions_count,
            created_at=m.created_at,
        )
        for m in msgs
    ]


@router.get("/eval-metrics")
def get_rag_eval_metrics(_current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    path = get_settings().eval_reports_path / "rag_metrics.json"
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RAG evaluation report not generated yet.")
    return json.loads(path.read_text(encoding="utf-8"))
