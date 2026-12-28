"""Actividad de un equipo del laboratorio durante una grabación.

Cada contenedor representa un equipo con un perfil. La semilla fija sus decisiones
(destinos, volúmenes y pausas); los instantes exactos dependen de la red. Los ataques se
anuncian por la salida estándar para etiquetar la grabación.
"""

import argparse
import copy
import json
import random
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

COMMON_PORTS = (21, 22, 23, 25, 53, 80, 110, 135, 139, 143, 443, 445, 993, 995, 1433, 1521)
COMMON_PORTS += (
    2049,
    3000,
    3306,
    3389,
    5000,
    5432,
    5900,
    5985,
    6379,
    8000,
    8080,
    8443,
    9200,
    27017,
)
MEGABYTE = 1_000_000

# Servicios que ofrecen los servidores, además de SSH y DNS. Todos responden por HTTP: el
# detector solo ve cabeceras, por lo que importan el puerto y el volumen, no el protocolo.
WEB_PORTS = (80, 443)
MAIL_PORTS = (587, 993)
APPLICATION_PORTS = (5432, 6379, 8080, 8443)
SERVICE_PORTS = WEB_PORTS + MAIL_PORTS + APPLICATION_PORTS
MONITORED_PORTS = (22, 80, 443, 3306, 5432, 8080, 9100)


def run(*command, timeout=120):
    return subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
        check=False,
    )


class Host:
    def __init__(self, options):
        self.rng = random.Random(options.seed)
        self.servers = options.servers.split(",")
        self.peers = options.peers.split(",")
        self.deadline = time.monotonic() + options.duration

    @property
    def active(self):
        return time.monotonic() < self.deadline

    def pause(self, low, high):
        time.sleep(max(0, min(self.rng.uniform(low, high), self.deadline - time.monotonic())))

    def fetch(self, server, *sizes, port=80, parallel=1):
        """Descarga recursos por HTTP, reutilizando conexiones como un navegador."""
        urls = []
        for size in sizes:
            urls += ["-o", "/dev/null", f"http://{server}:{port}/{size}"]
        run(
            "curl",
            "-s",
            "--parallel",
            "--parallel-immediate",
            "--parallel-max",
            str(parallel),
            *urls,
        )

    def resolve(self):
        name = f"host{self.rng.randrange(10_000)}.lab"
        run("dig", "+tries=1", "+time=1", f"@{self.servers[0]}", name)

    # Perfiles legítimos

    def office(self):
        """Puesto de trabajo: DNS, páginas con recursos en paralelo y correo."""
        while self.active:
            for _ in range(self.rng.randint(1, 4)):
                self.resolve()
            for server in self.rng.sample(self.servers, self.rng.randint(1, 2)):
                sizes = [self.rng.randint(500, 200_000) for _ in range(self.rng.randint(4, 25))]
                self.fetch(server, *sizes, port=self.rng.choice(WEB_PORTS), parallel=6)
            if self.rng.random() < 0.3:
                for port in MAIL_PORTS[: self.rng.randint(1, 2)]:
                    self.fetch(self.servers[-1], self.rng.randint(500, 50_000), port=port)
            self.pause(2, 15)

    def service(self):
        """Aplicación que consulta sus dependencias a intervalos casi regulares."""
        period = self.rng.uniform(0.5, 4)
        used = self.rng.sample(APPLICATION_PORTS, self.rng.randint(1, len(APPLICATION_PORTS)))
        dependencies = [(self.rng.choice(self.servers), port) for port in used]
        while self.active:
            server, port = self.rng.choice(dependencies)
            self.fetch(server, self.rng.randint(200, 5_000), port=port)
            self.pause(period * 0.8, period * 1.2)

    def admin(self):
        """Administración: sesiones SSH y comprobaciones periódicas de varios equipos."""
        while self.active:
            if self.rng.random() < 0.5:
                targets = self.rng.sample(self.peers, min(len(self.peers), self.rng.randint(5, 15)))
                ports = self.rng.sample(MONITORED_PORTS, self.rng.randint(1, 5))
                for target in targets:
                    run("ping", "-c", "1", "-W", "1", target)
                    for port in ports:
                        run("nc", "-z", "-w", "1", target, str(port))
            else:
                commands = "; ".join(
                    f"ls -la /usr/bin | head -{self.rng.randint(5, 60)}; "
                    f"sleep {self.rng.uniform(0.3, 3):.1f}"
                    for _ in range(self.rng.randint(2, 8))
                )
                run("ssh", self.rng.choice(self.servers), commands)
            self.pause(3, 20)

    def monitor(self):
        """Monitorización: revisa a la vez los mismos servicios en gran parte de la red."""
        targets = self.rng.sample(self.peers, self.rng.randint(12, min(30, len(self.peers))))
        ports = self.rng.sample(MONITORED_PORTS, self.rng.randint(1, 4))
        period = self.rng.uniform(30, 60)
        while self.active:
            checks = [
                threading.Thread(target=run, args=("nc", "-z", "-w", "1", target, str(port)))
                for target in targets
                for port in ports
            ]
            for check in checks:
                check.start()
            for check in checks:
                check.join()
            self.pause(period * 0.9, period * 1.1)

    def download(self):
        """Descargas grandes."""
        while self.active:
            self.fetch(self.rng.choice(self.servers), self.rng.randint(3, 25) * MEGABYTE, port=443)
            self.pause(5, 30)

    def backup(self):
        """Copia de seguridad: envía un volumen grande por SSH."""
        while self.active:
            volume = self.rng.randint(3, 12)
            server = self.rng.choice(self.servers)
            script = f"head -c {volume * MEGABYTE} /dev/urandom | ssh {server} 'cat > /dev/null'"
            run("sh", "-c", script)
            self.pause(15, 45)

    # Ataques

    def fast_scan(self):
        ports = self.rng.choice((100, 300, 1000, 5000))
        return self._nmap("-T4", "-p", f"1-{ports}", self.rng.choice(self.peers))

    def slow_scan(self):
        """Pocos puertos y pausas largas, para no destacar entre el tráfico habitual."""
        ports = self.rng.sample(COMMON_PORTS, self.rng.randint(15, len(COMMON_PORTS)))
        delay = f"{self.rng.choice((400, 800, 1500))}ms"
        listed = ",".join(map(str, ports))
        target = self.rng.choice(self.peers)
        return self._nmap("--max-retries", "0", "--scan-delay", delay, "-p", listed, target)

    def sweep(self):
        """Busca un mismo servicio en buena parte de la red."""
        port = self.rng.choice((22, 80, 445, 3389))
        targets = self.rng.sample(self.peers, self.rng.randint(8, len(self.peers)))
        return self._nmap("-T3", "-p", str(port), *targets)

    @staticmethod
    def _nmap(*arguments):
        return ("nmap", "-n", "-Pn", *arguments)

    def attack(self, name):
        """Repite un ataque sobre un equipo comprometido que mantiene su uso normal."""
        # Con un generador propio, las decisiones no dependen de cómo se alternen los hilos.
        background = copy.copy(self)
        background.rng = random.Random(self.rng.random())
        threading.Thread(target=background.office, daemon=True).start()
        self.pause(15, 30)
        while self.active:
            command = getattr(self, name)()
            print(json.dumps({"start": time.time(), "command": " ".join(command)}))
            run(*command)
            print(json.dumps({"end": time.time()}))
            self.pause(25, 40)


class Handler(BaseHTTPRequestHandler):
    """Responde a ``/<n>`` con ``n`` bytes."""

    protocol_version = "HTTP/1.1"

    def do_GET(self):
        size = int(self.path.strip("/") or 0)
        self.send_response(200)
        self.send_header("Content-Length", str(size))
        self.end_headers()
        block = bytes(65536)
        while size > 0:
            size -= self.wfile.write(block[:size])

    def log_message(self, *arguments):
        pass


def serve():
    subprocess.Popen(["/usr/sbin/sshd"])
    subprocess.Popen(["dnsmasq", "--no-resolv", "--address=/lab/10.0.0.1"])
    servers = [ThreadingHTTPServer(("", port), Handler) for port in SERVICE_PORTS]
    for server in servers[1:]:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    servers[0].serve_forever()


LEGITIMATE = ("office", "service", "admin", "monitor", "download", "backup")
ATTACKS = ("fast_scan", "slow_scan", "sweep")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("server", *LEGITIMATE, *ATTACKS))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--duration", type=float, default=60)
    parser.add_argument("--servers", default="")
    parser.add_argument("--peers", default="")
    options = parser.parse_args()
    if options.profile == "server":
        serve()
    host = Host(options)
    host.pause(0, 5)
    if options.profile in ATTACKS:
        host.attack(options.profile)
    else:
        getattr(host, options.profile)()


if __name__ == "__main__":
    main()
