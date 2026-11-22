from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import TaxProfile, User
from app.db.session import get_db
from app.security.audit_chain import append_audit_event
from app.security.auth import get_current_user
from app.security.crypto import get_crypto_service
from app.tax_engine.rules import RULES_BY_TAX_YEAR

router = APIRouter(prefix="/profile", tags=["profile"])


class TaxProfileOut(BaseModel):
    tax_year: int
    taxpayer_segment: str
    is_atl_filer: bool
    is_pseb_registered: bool
    pseb_number: str | None
    pseb_expiry_date: date | None
    sales_tax_compliant_flag: bool
    opt_out_154a_ftr: bool
    is_resident: bool
    prior_year_assessed_tax: Decimal
    prior_year_non_salary_income: Decimal
    opening_wealth_pkr: Decimal
    cnic: str | None = None
    ntn: str | None = None


class TaxProfileUpdate(BaseModel):
    taxpayer_segment: Literal["FREELANCER_IT", "SALARIED", "SOLO_BUSINESS_MIXED", "CREATOR"] = "FREELANCER_IT"
    is_atl_filer: bool = True
    is_pseb_registered: bool = False
    pseb_number: str | None = Field(default=None, max_length=64)
    pseb_expiry_date: date | None = None
    sales_tax_compliant_flag: bool = True
    opt_out_154a_ftr: bool = False
    is_resident: bool = True
    prior_year_assessed_tax: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))
    prior_year_non_salary_income: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))
    opening_wealth_pkr: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"))
    cnic: str | None = Field(default=None, max_length=20)
    ntn: str | None = Field(default=None, max_length=20)


def _validate_tax_year(tax_year: int) -> None:
    if tax_year not in RULES_BY_TAX_YEAR:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported tax year {tax_year}. Supported: {sorted(RULES_BY_TAX_YEAR)}.",
        )


def _to_profile_out(profile: TaxProfile, user: User) -> TaxProfileOut:
    crypto = get_crypto_service()
    return TaxProfileOut(
        tax_year=profile.tax_year,
        taxpayer_segment=profile.taxpayer_segment,
        is_atl_filer=profile.is_atl_filer,
        is_pseb_registered=profile.is_pseb_registered,
        pseb_number=(
            crypto.decrypt_str(
                profile.pseb_number_enc,
                aad=f"profile:{user.id}:{profile.tax_year}:pseb_number",
            )
            if profile.pseb_number_enc
            else None
        ),
        pseb_expiry_date=profile.pseb_expiry_date,
        sales_tax_compliant_flag=profile.sales_tax_compliant_flag,
        opt_out_154a_ftr=profile.opt_out_154a_ftr,
        is_resident=profile.is_resident,
        prior_year_assessed_tax=profile.prior_year_assessed_tax,
        prior_year_non_salary_income=profile.prior_year_non_salary_income,
        opening_wealth_pkr=profile.opening_wealth_pkr,
        cnic=crypto.decrypt_str(user.cnic_enc, aad=f"user:{user.id}:cnic") if user.cnic_enc else None,
        ntn=crypto.decrypt_str(user.ntn_enc, aad=f"user:{user.id}:ntn") if user.ntn_enc else None,
    )


@router.get("/{tax_year}", response_model=TaxProfileOut)
def get_profile(
    tax_year: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TaxProfileOut:
    _validate_tax_year(tax_year)
    profile = db.execute(
        select(TaxProfile).where(
            TaxProfile.user_id == current_user.id,
            TaxProfile.tax_year == tax_year,
        )
    ).scalar_one_or_none()
    if profile is None:
        profile = TaxProfile(user_id=current_user.id, tax_year=tax_year)
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return _to_profile_out(profile, current_user)


@router.put("/{tax_year}", response_model=TaxProfileOut)
def update_profile(
    tax_year: int,
    payload: TaxProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TaxProfileOut:
    _validate_tax_year(tax_year)
    crypto = get_crypto_service()

    profile = db.execute(
        select(TaxProfile).where(
            TaxProfile.user_id == current_user.id,
            TaxProfile.tax_year == tax_year,
        )
    ).scalar_one_or_none()
    if profile is None:
        profile = TaxProfile(user_id=current_user.id, tax_year=tax_year)
        db.add(profile)

    pseb_clean = payload.pseb_number.strip() if payload.pseb_number and payload.pseb_number.strip() else None
    profile.taxpayer_segment = payload.taxpayer_segment
    profile.is_atl_filer = payload.is_atl_filer
    profile.is_pseb_registered = payload.is_pseb_registered
    profile.pseb_number_enc = (
        crypto.encrypt_str(pseb_clean, aad=f"profile:{current_user.id}:{tax_year}:pseb_number")
        if pseb_clean
        else None
    )
    profile.pseb_expiry_date = payload.pseb_expiry_date
    profile.sales_tax_compliant_flag = payload.sales_tax_compliant_flag
    profile.opt_out_154a_ftr = payload.opt_out_154a_ftr
    profile.is_resident = payload.is_resident
    profile.prior_year_assessed_tax = payload.prior_year_assessed_tax
    profile.prior_year_non_salary_income = payload.prior_year_non_salary_income
    profile.opening_wealth_pkr = payload.opening_wealth_pkr

    if payload.cnic is not None:
        cnic_clean = payload.cnic.strip() or None
        current_user.cnic_enc = (
            crypto.encrypt_str(cnic_clean, aad=f"user:{current_user.id}:cnic")
            if cnic_clean
            else None
        )
    if payload.ntn is not None:
        ntn_clean = payload.ntn.strip() or None
        current_user.ntn_enc = (
            crypto.encrypt_str(ntn_clean, aad=f"user:{current_user.id}:ntn")
            if ntn_clean
            else None
        )

    db.commit()
    db.refresh(profile)

    append_audit_event(
        db,
        user_id=current_user.id,
        action="PROFILE_UPDATED",
        resource_type="tax_profile",
        resource_id=profile.id,
        payload={
            "tax_year": tax_year,
            "segment": payload.taxpayer_segment,
            "is_atl_filer": payload.is_atl_filer,
            "is_pseb_registered": payload.is_pseb_registered,
        },
    )

    return _to_profile_out(profile, current_user)
