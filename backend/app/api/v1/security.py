from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, User
from app.db.session import get_db
from app.security.audit_chain import verify_audit_chain
from app.security.auth import get_current_user

router = APIRouter(prefix="/security", tags=["security"])


class AuditLogEntryOut(BaseModel):
    seq_no: int
    timestamp: str
    action: str
    resource_type: str
    resource_id: str | None
    payload_sha256: str
    prev_hash: str
    entry_hash: str


class AuditVerifyOut(BaseModel):
    valid: bool
    total_entries: int
    broken_at_seq: int | None = None
    reason: str | None = None


@router.get("/audit-log", response_model=list[AuditLogEntryOut])
def list_audit_log(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AuditLogEntryOut]:
    rows = (
        db.execute(
            select(AuditLog)
            .where(AuditLog.user_id == current_user.id)
            .order_by(AuditLog.seq_no.desc())
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return [
        AuditLogEntryOut(
            seq_no=r.seq_no,
            timestamp=r.timestamp,
            action=r.action,
            resource_type=r.resource_type,
            resource_id=r.resource_id,
            payload_sha256=r.payload_sha256,
            prev_hash=r.prev_hash,
            entry_hash=r.entry_hash,
        )
        for r in rows
    ]


@router.get("/audit-log/verify", response_model=AuditVerifyOut)
def verify_audit_log(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuditVerifyOut:
    res = verify_audit_chain(db)
    return AuditVerifyOut(
        valid=res.valid,
        total_entries=res.total_entries,
        broken_at_seq=res.broken_at_seq,
        reason=res.reason,
    )
