import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

_TOKEN_PREFIX = "v1:"
_NONCE_SIZE = 12


class CryptoService:
    """AES-256-GCM encryption for PII database columns and Evidence Vault blobs."""

    def __init__(self, key: bytes | None = None) -> None:
        raw_key = key if key is not None else get_settings().master_key_bytes
        if len(raw_key) != 32:
            raise ValueError("AES-256-GCM key must be exactly 32 bytes.")
        self._aesgcm = AESGCM(raw_key)

    def encrypt_bytes(self, data: bytes, aad: bytes | None = None) -> bytes:
        nonce = os.urandom(_NONCE_SIZE)
        ct = self._aesgcm.encrypt(nonce, data, aad)
        return nonce + ct

    def decrypt_bytes(self, blob: bytes, aad: bytes | None = None) -> bytes:
        if len(blob) <= _NONCE_SIZE:
            raise ValueError("Encrypted blob is truncated or malformed.")
        nonce = blob[:_NONCE_SIZE]
        ct = blob[_NONCE_SIZE:]
        return self._aesgcm.decrypt(nonce, ct, aad)

    def encrypt_str(self, plaintext: str, aad: str | None = None) -> str:
        aad_bytes = aad.encode("utf-8") if aad else None
        encrypted = self.encrypt_bytes(plaintext.encode("utf-8"), aad=aad_bytes)
        encoded = base64.urlsafe_b64encode(encrypted).decode("ascii")
        return f"{_TOKEN_PREFIX}{encoded}"

    def decrypt_str(self, token: str, aad: str | None = None) -> str:
        if not token.startswith(_TOKEN_PREFIX):
            raise ValueError("Unsupported ciphertext token prefix.")
        raw_b64 = token[len(_TOKEN_PREFIX):]
        encrypted = base64.urlsafe_b64decode(raw_b64.encode("ascii"))
        aad_bytes = aad.encode("utf-8") if aad else None
        plain_bytes = self.decrypt_bytes(encrypted, aad=aad_bytes)
        return plain_bytes.decode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def get_crypto_service() -> CryptoService:
    return CryptoService()
