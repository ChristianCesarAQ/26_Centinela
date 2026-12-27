"""Firma y verificación ECDSA P-256 de los comandos de contención."""

from __future__ import annotations

import base64
import binascii
import json
import os
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .contracts import ActionCommand, SignedActionCommand


class InvalidCommandSignature(ValueError):
    """La firma está mal formada o no corresponde al comando recibido."""


class CommandSigner:
    """Firma y verifica comandos con claves PEM externas al código.

    Con la clave pública basta para verificar, lo que permite desplegar un verificador
    sin capacidad de emitir comandos. Si solo se aporta la privada, la pública se deriva
    de ella.
    """

    def __init__(
        self,
        private_key_pem: bytes | None = None,
        public_key_pem: bytes | None = None,
    ) -> None:
        self._private_key = self._load_private_key(private_key_pem)
        if public_key_pem is None and self._private_key is not None:
            self._public_key = self._private_key.public_key()
        else:
            self._public_key = self._load_public_key(public_key_pem)
        if self._private_key is None and self._public_key is None:
            raise ValueError("Se necesita una clave privada o pública MCP")

    def sign(self, command: ActionCommand) -> SignedActionCommand:
        if self._private_key is None:
            raise ValueError("No hay una clave privada MCP para firmar")
        signature = self._private_key.sign(
            self._payload(command),
            ec.ECDSA(hashes.SHA256()),
        )
        return SignedActionCommand(
            command=command,
            signature=self._encode(signature),
        )

    @classmethod
    def from_env(cls) -> "CommandSigner":
        private_path = os.environ.get("MCP_PRIVATE_KEY_PATH")
        public_path = os.environ.get("MCP_PUBLIC_KEY_PATH")
        if not private_path and not public_path:
            raise ValueError(
                "Define MCP_PRIVATE_KEY_PATH o MCP_PUBLIC_KEY_PATH"
            )
        return cls(
            private_key_pem=(
                Path(private_path).read_bytes() if private_path else None
            ),
            public_key_pem=(
                Path(public_path).read_bytes() if public_path else None
            ),
        )

    def verify(self, signed: SignedActionCommand) -> ActionCommand:
        if self._public_key is None:
            raise ValueError("No hay una clave pública MCP para verificar")
        try:
            self._public_key.verify(
                self._decode(signed.signature),
                self._payload(signed.command),
                ec.ECDSA(hashes.SHA256()),
            )
        except (InvalidSignature, ValueError) as error:
            raise InvalidCommandSignature(
                "La firma del comando MCP no es válida"
            ) from error
        return signed.command

    @staticmethod
    def _payload(command: ActionCommand) -> bytes:
        """Representación canónica del comando: mismos datos, mismos bytes.

        El orden de las claves y los separadores son fijos porque la firma cubre bytes;
        alterar este formato invalida las firmas ya emitidas.
        """
        payload = json.dumps(
            command.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
        )
        return payload.encode("utf-8")

    @staticmethod
    def _encode(signature: bytes) -> str:
        return base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")

    @staticmethod
    def _decode(signature: str) -> bytes:
        try:
            return base64.urlsafe_b64decode(
                signature + "=" * (-len(signature) % 4)
            )
        except (ValueError, binascii.Error) as error:
            raise InvalidCommandSignature(
                "La firma del comando MCP no es válida"
            ) from error

    @staticmethod
    def _load_private_key(
        private_key_pem: bytes | None,
    ) -> ec.EllipticCurvePrivateKey | None:
        if private_key_pem is None:
            return None
        key = serialization.load_pem_private_key(
            private_key_pem, password=None)
        if not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != "secp256r1":
            raise ValueError("La clave privada MCP debe usar ECDSA P-256")
        return key

    @staticmethod
    def _load_public_key(
        public_key_pem: bytes | None,
    ) -> ec.EllipticCurvePublicKey | None:
        if public_key_pem is None:
            return None
        key = serialization.load_pem_public_key(public_key_pem)
        if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
            raise ValueError("La clave pública MCP debe usar ECDSA P-256")
        return key
