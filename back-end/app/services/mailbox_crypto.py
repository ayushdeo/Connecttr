# app/services/mailbox_crypto.py
# Refresh tokens for connected mailboxes are stored encrypted with AES-256-GCM.
# Format: "v1." + base64url(12-byte nonce + ciphertext + 16-byte tag). The Java
# outreach engine (TokenCipher.java) reads the same format with the same key.
import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core import config


class MailboxKeyError(RuntimeError):
    """MAILBOX_TOKEN_KEY is missing or malformed."""


def _key() -> bytes:
    raw = config.MAILBOX_TOKEN_KEY
    if not raw:
        raise MailboxKeyError("MAILBOX_TOKEN_KEY is not set; connecting a mailbox needs it (see .env.example)")
    try:
        key = base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_")
    except ValueError as e:
        raise MailboxKeyError("MAILBOX_TOKEN_KEY is not valid base64") from e
    if len(key) != 32:
        raise MailboxKeyError("MAILBOX_TOKEN_KEY must decode to 32 bytes")
    return key


def encrypt(plaintext: str) -> str:
    nonce = os.urandom(12)
    ct = AESGCM(_key()).encrypt(nonce, plaintext.encode(), b"connecttr-mailbox")
    return "v1." + base64.urlsafe_b64encode(nonce + ct).decode().rstrip("=")


def decrypt(token: str) -> str:
    if not token.startswith("v1."):
        raise ValueError("unknown token format")
    blob = token[3:]
    data = base64.urlsafe_b64decode(blob + "=" * (-len(blob) % 4))
    return AESGCM(_key()).decrypt(data[:12], data[12:], b"connecttr-mailbox").decode()
