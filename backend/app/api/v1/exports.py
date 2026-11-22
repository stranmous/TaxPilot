from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ExportBundle, User
from app.db.session import get_db
from app.exports.packager import (
    ExportBundleOut,
    ExportGenerateRequest,
    ManifestVerificationResult,
    _resolve_safe_export_target,
    generate_export_bundle,
    verify_export_zip_bytes,
)
from app.security.audit_chain import append_audit_event
from app.security.auth import get_current_user

router = APIRouter(prefix="/exports", tags=["exports"])


@router.post("/generate", response_model=ExportBundleOut, status_code=status.HTTP_201_CREATED)
def generate_export_endpoint(
    payload: ExportGenerateRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExportBundleOut:
    req = payload or ExportGenerateRequest()
    try:
        bundle, meta = generate_export_bundle(
            db,
            user=current_user,
            tax_year=req.tax_year,
            tax_input=req.tax_input,
            wealth_input=req.wealth_input,
            include_evidence_files=req.include_evidence_files,
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return ExportBundleOut(
        id=bundle.id,
        tax_year=bundle.tax_year,
        manifest_sha256=bundle.manifest_sha256,
        iris_version_tag=bundle.iris_version_tag,
        entry_count=meta["entry_count"],
        total_tax_chargeable_pkr=meta["total_tax_chargeable_pkr"],
        wealth_status=meta["wealth_status"],
        created_at=bundle.created_at,
    )


@router.get("", response_model=list[ExportBundleOut])
@router.get("/", response_model=list[ExportBundleOut], include_in_schema=False)
def list_exports_endpoint(
    tax_year: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ExportBundleOut]:
    stmt = select(ExportBundle).where(ExportBundle.user_id == current_user.id)
    if tax_year is not None:
        stmt = stmt.where(ExportBundle.tax_year == tax_year)
    rows = db.execute(stmt.order_by(ExportBundle.created_at.desc())).scalars().all()
    return [
        ExportBundleOut(
            id=r.id,
            tax_year=r.tax_year,
            manifest_sha256=r.manifest_sha256,
            iris_version_tag=r.iris_version_tag,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/{bundle_id}/download")
def download_export_endpoint(
    bundle_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    bundle = db.execute(
        select(ExportBundle).where(
            ExportBundle.id == bundle_id,
            ExportBundle.user_id == current_user.id,
        )
    ).scalar_one_or_none()
    if bundle is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export bundle not found.")

    try:
        zip_path = _resolve_safe_export_target(bundle.zip_path)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not zip_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export archive missing on disk.")

    zip_bytes = zip_path.read_bytes()
    append_audit_event(
        db,
        user_id=current_user.id,
        action="EXPORT_PACK_DOWNLOADED",
        resource_type="export_bundle",
        resource_id=bundle.id,
        payload={"tax_year": bundle.tax_year, "manifest_sha256": bundle.manifest_sha256},
    )
    filename = f"taxpilot_iris_pack_TY{bundle.tax_year}_{bundle.id[:8]}.zip"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{bundle_id}/verify", response_model=ManifestVerificationResult)
def verify_export_endpoint(
    bundle_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ManifestVerificationResult:
    bundle = db.execute(
        select(ExportBundle).where(
            ExportBundle.id == bundle_id,
            ExportBundle.user_id == current_user.id,
        )
    ).scalar_one_or_none()
    if bundle is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export bundle not found.")

    try:
        zip_path = _resolve_safe_export_target(bundle.zip_path)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if not zip_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export archive missing on disk.")

    return verify_export_zip_bytes(
        zip_path.read_bytes(),
        bundle_id=bundle.id,
        expected_manifest_sha256=bundle.manifest_sha256,
    )
