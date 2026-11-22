import hashlib
import json
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog

GENESIS_PREV_HASH = "GENESIS"
_AUDIT_CHAIN_LOCK = threading.Lock()


@dataclass(frozen=True)
class AuditVerifyResult:
    valid: bool
    total_entries: int
    broken_at_seq: int | None = None
    reason: str | None = None


def _canonical_payload_hash(payload: dict[str, Any] | None) -> str:
    canonical = json.dumps(payload or {}, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _compute_entry_hash(
    seq_no: int,
    timestamp: str,
    user_id: str | None,
    action: str,
    resource_type: str,
    resource_id: str | None,
    payload_sha256: str,
    prev_hash: str,
) -> str:
    raw = (
        f"{seq_no}|{timestamp}|{user_id or 'SYSTEM'}|{action}|"
        f"{resource_type}|{resource_id or ''}|{payload_sha256}|{prev_hash}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def append_audit_event(
    db: Session,
    *,
    user_id: str | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    payload: dict[str, Any] | None = None,
    commit: bool = True,
) -> AuditLog:
    """Appends an immutable SHA-256 hash-chained audit event."""
    with _AUDIT_CHAIN_LOCK:
        last_row = db.execute(
            select(AuditLog).order_by(AuditLog.seq_no.desc()).limit(1)
        ).scalar_one_or_none()

        next_seq = 1 if last_row is None else last_row.seq_no + 1
        prev_hash = GENESIS_PREV_HASH if last_row is None else last_row.entry_hash
        timestamp = datetime.now(UTC).isoformat()
        payload_hash = _canonical_payload_hash(payload)
        entry_hash = _compute_entry_hash(
            seq_no=next_seq,
            timestamp=timestamp,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            payload_sha256=payload_hash,
            prev_hash=prev_hash,
        )

        entry = AuditLog(
            seq_no=next_seq,
            timestamp=timestamp,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            payload_sha256=payload_hash,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )
        db.add(entry)
        if commit:
            db.commit()
            db.refresh(entry)
        else:
            db.flush()
        return entry


def verify_audit_chain(db: Session) -> AuditVerifyResult:
    """Replays the entire SHA-256 audit chain from GENESIS to detect tampering or deletions."""
    rows = db.execute(select(AuditLog).order_by(AuditLog.seq_no.asc())).scalars().all()
    if not rows:
        return AuditVerifyResult(valid=True, total_entries=0)

    expected_prev = GENESIS_PREV_HASH
    expected_seq = 1

    for row in rows:
        if row.seq_no != expected_seq:
            return AuditVerifyResult(
                valid=False,
                total_entries=len(rows),
                broken_at_seq=row.seq_no,
                reason=f"Sequence gap detected: expected seq_no {expected_seq}, got {row.seq_no}.",
            )
        if row.prev_hash != expected_prev:
            return AuditVerifyResult(
                valid=False,
                total_entries=len(rows),
                broken_at_seq=row.seq_no,
                reason=f"Previous hash mismatch at seq_no {row.seq_no}.",
            )
        recomputed = _compute_entry_hash(
            seq_no=row.seq_no,
            timestamp=row.timestamp,
            user_id=row.user_id,
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            payload_sha256=row.payload_sha256,
            prev_hash=row.prev_hash,
        )
        if recomputed != row.entry_hash:
            return AuditVerifyResult(
                valid=False,
                total_entries=len(rows),
                broken_at_seq=row.seq_no,
                reason=f"Entry hash tampered at seq_no {row.seq_no}.",
            )
        expected_prev = row.entry_hash
        expected_seq += 1

    return AuditVerifyResult(valid=True, total_entries=len(rows))
