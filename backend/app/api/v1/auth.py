import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import TaxProfile, User
from app.db.session import get_db
from app.security.audit_chain import append_audit_event
from app.security.auth import (
    create_token,
    decode_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.security.crypto import get_crypto_service

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=150)
    cnic: str | None = Field(default=None, max_length=20)
    ntn: str | None = Field(default=None, max_length=20)
    taxpayer_segment: Literal["FREELANCER_IT", "SALARIED", "SOLO_BUSINESS_MIXED", "CREATOR"] = "FREELANCER_IT"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    cnic: str | None
    ntn: str | None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserOut


def _clean_optional(val: str | None) -> str | None:
    if val is None:
        return None
    stripped = val.strip()
    return stripped if stripped else None


def _serialize_user(user: User) -> UserOut:
    crypto = get_crypto_service()
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=crypto.decrypt_str(user.full_name_enc, aad=f"user:{user.id}:full_name"),
        cnic=crypto.decrypt_str(user.cnic_enc, aad=f"user:{user.id}:cnic") if user.cnic_enc else None,
        ntn=crypto.decrypt_str(user.ntn_enc, aad=f"user:{user.id}:ntn") if user.ntn_enc else None,
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    existing = db.execute(select(User).where(User.email == payload.email.lower())).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    crypto = get_crypto_service()
    user_id = str(uuid.uuid4())
    cnic_clean = _clean_optional(payload.cnic)
    ntn_clean = _clean_optional(payload.ntn)
    user = User(
        id=user_id,
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        full_name_enc=crypto.encrypt_str(payload.full_name.strip(), aad=f"user:{user_id}:full_name"),
        cnic_enc=crypto.encrypt_str(cnic_clean, aad=f"user:{user_id}:cnic") if cnic_clean else None,
        ntn_enc=crypto.encrypt_str(ntn_clean, aad=f"user:{user_id}:ntn") if ntn_clean else None,
    )
    db.add(user)
    db.flush()

    default_profile = TaxProfile(
        user_id=user.id,
        tax_year=2027,
        taxpayer_segment=payload.taxpayer_segment,
    )
    db.add(default_profile)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc
    db.refresh(user)

    append_audit_event(
        db,
        user_id=user.id,
        action="USER_REGISTER",
        resource_type="user",
        resource_id=user.id,
        payload={"segment": payload.taxpayer_segment},
    )

    return TokenResponse(
        access_token=create_token(user.id, "access"),
        refresh_token=create_token(user.id, "refresh"),
        user=_serialize_user(user),
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.execute(select(User).where(User.email == payload.email.lower())).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    append_audit_event(
        db,
        user_id=user.id,
        action="USER_LOGIN",
        resource_type="user",
        resource_id=user.id,
    )

    return TokenResponse(
        access_token=create_token(user.id, "access"),
        refresh_token=create_token(user.id, "refresh"),
        user=_serialize_user(user),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_tokens(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    decoded = decode_token(payload.refresh_token, expected_type="refresh")
    user = db.get(User, decoded["sub"])
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found.")

    return TokenResponse(
        access_token=create_token(user.id, "access"),
        refresh_token=create_token(user.id, "refresh"),
        user=_serialize_user(user),
    )


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    return _serialize_user(current_user)
