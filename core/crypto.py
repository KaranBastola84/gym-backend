"""Symmetric encryption for stored device templates (FR-58)."""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings


def _fernet():
    # Derive a 32-byte key from the project secret so templates are not stored in plain text.
    digest = hashlib.sha256(settings.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_text(value):
    return _fernet().encrypt(value.encode()).decode()


def decrypt_text(token):
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return ""


def hash_credential_code(code):
    return hashlib.sha256(code.strip().encode()).hexdigest()
