"""Certificados con los que la API se identifica ante los sensores.

Se ejecuta durante la instalación, mediante ``docker compose run --rm keygen``. Crea una
autoridad certificadora propia de cada instalación y, firmado por ella, el certificado de la
API. Repetirlo renueva el certificado si está próximo a vencer. Los sensores solo necesitan el
certificado de la autoridad, por lo que una renovación no obliga a modificarlos.
"""

from __future__ import annotations

import argparse
import os
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

CA_KEY_FILE = "ca-private-key.pem"
CA_CERTIFICATE_FILE = "ca-certificate.pem"
API_KEY_FILE = "api-private-key.pem"
API_CERTIFICATE_FILE = "api-certificate.pem"

DEFAULT_NAMES = ("localhost", "127.0.0.1")
CA_VALIDITY = timedelta(days=3650)
API_VALIDITY = timedelta(days=397)
RENEWAL_MARGIN = timedelta(days=30)
# Tolera pequeñas diferencias de reloj entre la API y el sensor.
CLOCK_SKEW = timedelta(minutes=5)


def create_authority(now: datetime) -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Centinela-IA CA")])
    certificate = (
        _builder(name, name, key.public_key(), now, CA_VALIDITY)
        # path_length=0: no puede autorizar a otras autoridades.
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(_key_usage(key_cert_sign=True, crl_sign=True), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    return key, certificate


def issue_certificate(
    authority_key: ec.EllipticCurvePrivateKey,
    authority: x509.Certificate,
    names: Iterable[str],
    now: datetime,
) -> tuple[ec.EllipticCurvePrivateKey, x509.Certificate]:
    """Emite un certificado de servidor para esos nombres o direcciones."""
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Centinela-IA API")])
    authority_id = authority.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value
    certificate = (
        _builder(subject, authority.subject, key.public_key(), now, API_VALIDITY)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(_key_usage(digital_signature=True), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectAlternativeName(map(_general_name, names)), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(authority_id),
            critical=False,
        )
        .sign(authority_key, hashes.SHA256())
    )
    return key, certificate


def ensure_certificates(
    directory: Path, names: Iterable[str] = (), now: datetime | None = None
) -> bool:
    """Crea o renueva lo que falte e indica si emitió un certificado.

    Sin ``names`` se conservan los del certificado anterior.
    """
    now = now or datetime.now(UTC)
    directory.mkdir(parents=True, exist_ok=True)
    authority_key, authority, is_new = _load_or_create_authority(directory, now)

    certificate_path = directory / API_CERTIFICATE_FILE
    current = None
    if certificate_path.exists() and (directory / API_KEY_FILE).exists():
        current = x509.load_pem_x509_certificate(certificate_path.read_bytes())
    current_names = _names(current) if current else set()
    wanted = set(names) or current_names or set(DEFAULT_NAMES)
    if (
        current
        and not is_new
        and wanted == current_names
        and now < current.not_valid_after_utc - RENEWAL_MARGIN
    ):
        return False

    key, certificate = issue_certificate(authority_key, authority, sorted(wanted), now)
    _write(directory / API_KEY_FILE, _pem(key), 0o600)
    _write(certificate_path, certificate.public_bytes(serialization.Encoding.PEM), 0o644)
    return True


def _load_or_create_authority(directory: Path, now: datetime):
    key_path, certificate_path = directory / CA_KEY_FILE, directory / CA_CERTIFICATE_FILE
    existing = [path for path in (key_path, certificate_path) if path.exists()]
    if len(existing) == 1:
        # Crear otra dejaría sin conexión a los sensores que confían en la anterior.
        raise FileExistsError(
            f"solo existe {existing[0].name}; recupera el otro archivo de la autoridad "
            "o elimina este para crear una nueva"
        )
    if existing:
        key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        return key, x509.load_pem_x509_certificate(certificate_path.read_bytes()), False
    key, certificate = create_authority(now)
    _write(key_path, _pem(key), 0o600)
    _write(certificate_path, certificate.public_bytes(serialization.Encoding.PEM), 0o644)
    return key, certificate, True


def _builder(subject, issuer, public_key, now, validity) -> x509.CertificateBuilder:
    return (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(public_key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - CLOCK_SKEW)
        .not_valid_after(now + validity)
    )


def _key_usage(**enabled: bool) -> x509.KeyUsage:
    usages = dict.fromkeys(
        (
            "digital_signature",
            "content_commitment",
            "key_encipherment",
            "data_encipherment",
            "key_agreement",
            "key_cert_sign",
            "crl_sign",
            "encipher_only",
            "decipher_only",
        ),
        False,
    )
    return x509.KeyUsage(**{**usages, **enabled})


def _general_name(name: str) -> x509.GeneralName:
    try:
        return x509.IPAddress(ip_address(name))
    except ValueError:
        return x509.DNSName(name)


def _names(certificate: x509.Certificate) -> set[str]:
    extension = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName)
    return {str(name.value) for name in extension.value}


def _pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def _write(path: Path, data: bytes, mode: int) -> None:
    """Escribe el archivo con sus permisos definitivos y lo sustituye de una sola vez."""
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m app.tls",
        description="Crea o renueva el certificado con el que la API se identifica.",
    )
    parser.add_argument("directory", type=Path, help="directorio de los archivos PEM")
    parser.add_argument(
        "--name",
        action="append",
        default=[],
        help="nombre o IP que usan los sensores para conectar; puede repetirse",
    )
    args = parser.parse_args(argv)
    try:
        issued = ensure_certificates(args.directory, args.name)
    except (OSError, ValueError) as error:
        raise SystemExit(f"No se generó el certificado: {error}") from error
    if issued:
        print(f"Certificado de la API emitido en {args.directory}; reinicia el backend")
    else:
        print(f"El certificado de la API en {args.directory} sigue vigente")


if __name__ == "__main__":
    main()
