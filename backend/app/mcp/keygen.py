"""Genera el par de claves ECDSA P-256 que firma los comandos MCP.

Se ejecuta durante la instalación, antes de levantar el backend:

    docker compose run --rm mcp-keygen

El servicio monta ./secrets en /keys y escribe mcp-private-key.pem y
mcp-public-key.pem, que el backend lee desde /run/secrets. Un par existente se
conserva salvo que se solicite su rotación con --force. La clave privada nunca se
muestra en pantalla.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

PRIVATE_KEY_FILE = "mcp-private-key.pem"
PUBLIC_KEY_FILE = "mcp-public-key.pem"


def generate_key_pair() -> tuple[bytes, bytes]:
    """Devuelve la clave privada (PKCS#8) y la pública, ambas en PEM."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


def _write_new(path: Path, data: bytes, mode: int) -> None:
    # Los permisos se aplican en la propia creación: ajustarlos después dejaría un
    # intervalo en el que otros usuarios podrían leer la clave. O_EXCL impide, además,
    # sobrescribir un archivo existente o seguir un enlace simbólico.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


def write_key_pair(directory: Path, force: bool = False) -> bool:
    """Escribe un par de claves nuevo e indica si lo hizo.

    Devuelve False si ya había un par completo. Un par incompleto se considera un error
    y solo se sustituye con ``force``, porque puede ser la única copia de una clave en uso.
    """
    private_path = directory / PRIVATE_KEY_FILE
    public_path = directory / PUBLIC_KEY_FILE
    existing = [path for path in (private_path, public_path) if path.exists()]
    if existing and not force:
        if len(existing) == 2:
            return False
        raise FileExistsError(
            f"solo existe {existing[0].name}; el par está incompleto. "
            "Usa --force para generar uno nuevo"
        )

    directory.mkdir(parents=True, exist_ok=True)
    for path in existing:
        path.unlink()
    private_pem, public_pem = generate_key_pair()
    _write_new(private_path, private_pem, 0o600)
    _write_new(public_path, public_pem, 0o644)
    return True


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m app.mcp.keygen",
        description="Genera las claves ECDSA P-256 que firman los comandos MCP.",
    )
    parser.add_argument(
        "directory", type=Path, help="directorio donde se escriben los archivos PEM"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="reemplaza el par existente; las acciones pendientes firmadas con "
        "la clave anterior dejarán de verificarse",
    )
    args = parser.parse_args(argv)

    try:
        created = write_key_pair(args.directory, force=args.force)
    except OSError as error:
        raise SystemExit(f"No se generaron las claves MCP: {error}") from error
    if created:
        print(
            f"Claves MCP generadas en {args.directory}: {PRIVATE_KEY_FILE} "
            f"(privada, no la compartas) y {PUBLIC_KEY_FILE}"
        )
    else:
        print(
            f"Claves MCP: ya existen en {args.directory} (no se reemplazan; "
            "usa --force para rotarlas)"
        )


if __name__ == "__main__":
    main()
