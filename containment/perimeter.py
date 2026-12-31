"""Bloqueo de direcciones externas en el firewall perimetral."""

from __future__ import annotations

import contextlib
import http.client
import json
import socket
from pathlib import Path

from mechanism import MechanismError

TIMEOUT_S = 10


class _LocalConnection(http.client.HTTPConnection):
    """HTTP por un socket local: el firewall no expone sus controles en ninguna red."""

    def __init__(self, path: Path) -> None:
        super().__init__("firewall", timeout=TIMEOUT_S)
        self._path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(str(self._path))


class PerimeterFirewall:
    """Implementa ``Mechanism``. El identificador de cada contención es la propia dirección."""

    def __init__(self, socket_path: Path) -> None:
        self._path = socket_path

    def locate(self, ip: str) -> str:
        return ip

    def isolate(self, target: str, ip: str) -> None:
        try:
            if ip not in self._request("PUT", f"/blocks/{ip}"):
                raise MechanismError("El firewall no aplicó el bloqueo")
        except MechanismError:
            self._undo(ip)
            raise

    def release(self, target: str, ip: str) -> None:
        if ip in self._request("DELETE", f"/blocks/{ip}"):
            raise MechanismError("El firewall mantiene el bloqueo")

    def is_isolated(self, target: str) -> bool:
        return target in self._request("GET", "/blocks")

    def _undo(self, ip: str) -> None:
        # Si la respuesta se perdió, el bloqueo podría estar activo sin nadie que lo retire.
        with contextlib.suppress(MechanismError):
            self._request("DELETE", f"/blocks/{ip}")

    def _request(self, method: str, path: str) -> list[str]:
        """Realiza la operación y devuelve las direcciones que quedan bloqueadas."""
        connection = _LocalConnection(self._path)
        try:
            connection.request(method, path)
            response = connection.getresponse()
            body = response.read()
            if response.status != 200:
                raise MechanismError("El firewall rechazó la operación")
            return json.loads(body)["blocked"]
        except (OSError, http.client.HTTPException, ValueError, KeyError) as error:
            raise MechanismError("El firewall no está disponible") from error
        finally:
            connection.close()
