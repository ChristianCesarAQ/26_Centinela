"""Almacenamiento y verificación de contraseñas con Argon2id."""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_LENGTH = 12
MAX_LENGTH = 128  # evita que una entrada desmesurada agote recursos al calcular el hash

# Se adoptan los parámetros recomendados por la biblioteca. Si cambian en una versión
# posterior, needs_rehash permite actualizar cada hash en el siguiente acceso.
_hasher = PasswordHasher()

# Hash con el que se compara cuando la cuenta no existe. Iguala el tiempo de respuesta
# e impide deducir qué correos están registrados.
_DUMMY_HASH = _hasher.hash("centinela-contraseña-ficticia")


def validate_password_strength(password: str) -> None:
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise ValueError(
            f"La contraseña debe tener entre {MIN_LENGTH} y {MAX_LENGTH} caracteres")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str | None, password: str) -> bool:
    """Verifica la contraseña con un coste equivalente exista o no la cuenta."""
    try:
        _hasher.verify(stored_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return stored_hash is not None


def needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)