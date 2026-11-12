"""Contraseñas con Argon2id. Nunca se guardan ni se registran en claro."""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_LENGTH = 12
MAX_LENGTH = 128  # acota el trabajo de Argon2 ante entradas enormes

# PasswordHasher() usa Argon2id con los parámetros por defecto de la librería.
_hasher = PasswordHasher()

# Si el correo no existe se verifica contra este hash ficticio, para que la
# respuesta tarde lo mismo y no revele qué correos están registrados.
_DUMMY_HASH = _hasher.hash("centinela-contraseña-ficticia")


def validate_password_strength(password: str) -> None:
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise ValueError(
            f"La contraseña debe tener entre {MIN_LENGTH} y {MAX_LENGTH} caracteres")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str | None, password: str) -> bool:
    try:
        _hasher.verify(stored_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return stored_hash is not None


def needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)