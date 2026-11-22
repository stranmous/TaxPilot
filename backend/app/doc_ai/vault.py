from __future__ import annotations

from pathlib import Path

from app.core.config import get_settings
from app.security.crypto import get_crypto_service


def _doc_aad(user_id: str, doc_id: str) -> bytes:
    return f"doc:{user_id}:{doc_id}".encode("utf-8")


def _resolve_safe_vault_target(rel_path: str) -> Path:
    vault_root = get_settings().vault_path.resolve()
    target = (vault_root / rel_path).resolve()
    if not target.is_relative_to(vault_root):
        raise ValueError("Vault path traversal attempt blocked.")
    return target


def store_encrypted_blob(user_id: str, doc_id: str, raw_bytes: bytes) -> str:
    """Encrypts uploaded file bytes with AES-256-GCM + tenant/doc AAD and writes inside vault."""
    rel = f"{user_id}/{doc_id}.enc"
    target = _resolve_safe_vault_target(rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    blob = get_crypto_service().encrypt_bytes(raw_bytes, aad=_doc_aad(user_id, doc_id))
    target.write_bytes(blob)
    return rel


def load_encrypted_blob(user_id: str, doc_id: str, rel_path: str) -> bytes:
    """Decrypts an encrypted vault blob verifying tenant/doc AAD and containment inside vault."""
    target = _resolve_safe_vault_target(rel_path)
    if not target.exists():
        raise FileNotFoundError(f"Encrypted vault blob missing at {rel_path}.")
    blob = target.read_bytes()
    return get_crypto_service().decrypt_bytes(blob, aad=_doc_aad(user_id, doc_id))


def delete_encrypted_blob(rel_path: str) -> None:
    target = _resolve_safe_vault_target(rel_path)
    if target.exists():
        target.unlink()
