"""Firewall perimetral del laboratorio: bloquea direcciones IP con nftables.

Une la red externa con la corporativa y descarta el tráfico de las direcciones bloqueadas.
Recibe las órdenes por un socket local que solo comparte con el servicio de contención, de modo
que sus controles no son accesibles desde ninguna de las redes que protege.
"""

from __future__ import annotations

import json
import os
import subprocess
from http.server import BaseHTTPRequestHandler
from ipaddress import ip_address
from pathlib import Path
from socketserver import UnixStreamServer

SOCKET = Path(os.environ.get("FIREWALL_SOCKET") or "/run/firewall/control.sock")

# El descarte precede a cualquier otra regla: afecta también a las conexiones ya abiertas.
RULES = """
table inet centinela {
    set blocked4 { type ipv4_addr; }
    set blocked6 { type ipv6_addr; }
    chain forward {
        type filter hook forward priority filter; policy accept;
        ip saddr @blocked4 drop
        ip daddr @blocked4 drop
        ip6 saddr @blocked6 drop
        ip6 daddr @blocked6 drop
    }
}
"""


def nft(*arguments: str, rules: str | None = None) -> str:
    result = subprocess.run(
        ["nft", *arguments], input=rules, capture_output=True, text=True, timeout=5, check=False
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "nft terminó con error")
    return result.stdout


class Blocklist:
    """Direcciones bloqueadas. El estado vive en nftables, no en este proceso."""

    def __init__(self, run=nft) -> None:
        self._run = run

    def load(self) -> None:
        self._run("-f", "-", rules=RULES)

    def list(self) -> set[str]:
        blocked = set()
        for name in ("blocked4", "blocked6"):
            output = json.loads(self._run("-j", "list", "set", "inet", "centinela", name))
            for item in output["nftables"]:
                blocked.update(item.get("set", {}).get("elem", ()))
        return {str(ip_address(ip)) for ip in blocked}

    def add(self, ip: str) -> None:
        self._change("add", ip)

    def remove(self, ip: str) -> None:
        if ip in self.list():
            self._change("delete", ip)

    def _change(self, operation: str, ip: str) -> None:
        name = f"blocked{ip_address(ip).version}"
        self._run(operation, "element", "inet", "centinela", name, f"{{ {ip} }}")


class Handler(BaseHTTPRequestHandler):
    """``GET /blocks`` lista; ``PUT`` y ``DELETE /blocks/<ip>`` bloquean y desbloquean."""

    blocklist = Blocklist()

    def do_GET(self) -> None:
        if self.path == "/blocks":
            self._reply(lambda: None)
        else:
            self._send(404, {"error": "ruta desconocida"})

    def do_PUT(self) -> None:
        self._modify(self.blocklist.add)

    def do_DELETE(self) -> None:
        self._modify(self.blocklist.remove)

    def _modify(self, change) -> None:
        prefix, _, value = self.path.rpartition("/")
        try:
            # La dirección normalizada es lo único que llega a la línea de órdenes de nft.
            ip = str(ip_address(value))
        except ValueError:
            prefix = ""
        if prefix != "/blocks":
            self._send(404, {"error": "se esperaba /blocks/<dirección IP>"})
            return
        self._reply(lambda: change(ip))

    def _reply(self, action) -> None:
        """Responde siempre con el estado que nftables tiene después de la operación."""
        try:
            action()
            blocked = sorted(self.blocklist.list())
        except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
            print(f"Error de nftables: {error}", flush=True)
            self._send(500, {"error": "nftables rechazó la operación"})
            return
        self._send(200, {"blocked": blocked})

    def _send(self, status: int, body: dict) -> None:
        content = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def address_string(self) -> str:
        return "contención"  # un socket local no tiene dirección de origen


def serve(path: Path = SOCKET, handler: type = Handler) -> UnixStreamServer:
    path.unlink(missing_ok=True)  # el de una ejecución anterior impediría escuchar
    server = UnixStreamServer(str(path), handler)
    # El servicio de contención no se ejecuta como root. El límite es el volumen, que ningún
    # otro contenedor monta.
    path.chmod(0o666)
    return server


if __name__ == "__main__":
    Handler.blocklist.load()
    with serve() as control:
        print("Firewall en marcha", flush=True)
        control.serve_forever()
