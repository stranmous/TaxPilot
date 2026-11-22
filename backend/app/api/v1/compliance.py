from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.compliance.calendar_engine import (
    ComplianceCalendarResponse,
    ComplianceEventOut,
    get_compliance_calendar,
    sync_compliance_calendar,
    update_compliance_event_status,
)
from app.db.models import User
from app.db.session import get_db
from app.security.audit_chain import append_audit_event
from app.security.auth import get_current_user

router = APIRouter(prefix="/compliance", tags=["compliance"])


class ComplianceEventStatusUpdate(BaseModel):
    status: Literal["OPEN", "COMPLETED", "DISMISSED"]


@router.get("/calendar", response_model=ComplianceCalendarResponse)
def get_calendar(
    tax_year: int = Query(default=2027),
    as_of: date | None = Query(default=None),
    refresh: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComplianceCalendarResponse:
    try:
        return get_compliance_calendar(
            db,
            user=current_user,
            tax_year=tax_year,
            as_of=as_of,
            refresh=refresh,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/sync", response_model=ComplianceCalendarResponse)
def sync_calendar(
    tax_year: int = Query(default=2027),
    as_of: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComplianceCalendarResponse:
    try:
        resp = sync_compliance_calendar(db, user=current_user, tax_year=tax_year, as_of=as_of)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    append_audit_event(
        db,
        user_id=current_user.id,
        action="COMPLIANCE_SYNCED",
        resource_type="compliance_calendar",
        resource_id=str(tax_year),
        payload={
            "tax_year": tax_year,
            "open_count": resp.summary.open_count,
            "critical_count": resp.summary.critical_count,
        },
    )
    return resp


@router.get("/alerts", response_model=list[ComplianceEventOut])
def list_active_alerts(
    tax_year: int = Query(default=2027),
    as_of: date | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ComplianceEventOut]:
    try:
        cal = sync_compliance_calendar(db, user=current_user, tax_year=tax_year, as_of=as_of)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return [
        ev
        for ev in cal.events
        if ev.status == "OPEN" and ev.severity in {"CRITICAL", "HIGH", "MEDIUM"}
    ]


@router.patch("/events/{event_id}", response_model=ComplianceEventOut)
def patch_event_status(
    event_id: str,
    payload: ComplianceEventStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComplianceEventOut:
    try:
        updated = update_compliance_event_status(
            db,
            user=current_user,
            event_id=event_id,
            new_status=payload.status,
        )
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    append_audit_event(
        db,
        user_id=current_user.id,
        action="COMPLIANCE_EVENT_UPDATED",
        resource_type="compliance_event",
        resource_id=updated.id,
        payload={
            "event_key": updated.event_key,
            "new_status": updated.status,
        },
    )
    return updated
