"""Graba tráfico etiquetado entre contenedores para evaluar el detector.

Uso: python3 sensor/evaluation/record.py <partición> --seed N [--duration S]
         [--legitimate-only | --decisions]

Crea una red propia con servidores, equipos legítimos y equipos comprometidos, y guarda
en ``data/`` las cabeceras de los paquetes y la actividad de cada equipo. Cada partición
es una grabación independiente: ninguna sesión puede aparecer en dos de ellas.
"""

import argparse
import gzip
import json
import random
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / "data"
IMAGE = "centinela-eval-lab"
NETWORK = "centinela-eval"
BRIDGE = "br-eval"
SUBNET = "172.31.252"

SERVERS = 3
LEGITIMATE = {"office": 8, "service": 5, "admin": 4, "download": 3, "backup": 2}
ATTACKERS = {"fast_scan": 3, "slow_scan": 3, "sweep": 3}
# Composición para evaluar decisiones: abundan los casos ambiguos y no el tráfico corriente.
DECISIONS = {"office": 5, "service": 2, "admin": 12, "monitor": 4}
DECISIONS |= {"fast_scan": 2, "slow_scan": 5, "sweep": 5}
# Bytes que se conservan de cada paquete: las cabeceras Ethernet, IP y TCP. El contenido no
# interviene en la detección.
HEADER_BYTES = 74


def docker(*arguments, check=True):
    result = subprocess.run(
        ("docker", *arguments),
        capture_output=True,
        text=True,
        check=False,
        stdin=subprocess.DEVNULL,
    )
    if check and result.returncode:
        raise RuntimeError(f"docker {arguments[0]}: {result.stderr.strip()}")
    return result.stdout


def plan_hosts(seed, groups):
    """Asigna perfil, dirección y semilla a cada equipo."""
    rng = random.Random(seed)
    profiles = [profile for profile, count in groups.items() for _ in range(count)]
    # Direcciones al azar para que el perfil no se deduzca de la IP.
    addresses = rng.sample(range(20, 250), len(profiles))
    hosts = {
        f"{SUBNET}.{address}": {"profile": profile, "seed": rng.randrange(2**31)}
        for address, profile in zip(addresses, profiles, strict=True)
    }
    servers = {f"{SUBNET}.{10 + index}": {"profile": "server"} for index in range(SERVERS)}
    return servers | hosts


def start(ip, name, *arguments):
    docker(
        *("run", "-d", "--init", "--name", name, "--label", NETWORK, "--memory", "128m"),
        *("--network", NETWORK, "--ip", ip, IMAGE, *arguments),
    )


def remove_lab():
    containers = docker("ps", "-aq", "--filter", f"label={NETWORK}").split()
    if containers:
        docker("rm", "-f", *containers)
    docker("network", "rm", NETWORK, check=False)


def record(hosts, duration, capture_dir):
    docker(
        *("network", "create", "--subnet", f"{SUBNET}.0/24"),
        *("-o", f"com.docker.network.bridge.name={BRIDGE}", NETWORK),
    )
    servers = [ip for ip, host in hosts.items() if host["profile"] == "server"]
    for ip in servers:
        start(ip, f"eval-{ip}", "server")
    docker(
        *("run", "-d", "--name", "eval-capture", "--label", NETWORK, "--network", "host"),
        *("-v", f"{capture_dir}:/capture", "--entrypoint", "tcpdump", IMAGE),
        *("-i", BRIDGE, "-s", str(HEADER_BYTES), "-B", "16384", "-Z", "root"),
        *("-w", "/capture/traffic.pcap", "ip"),
    )
    time.sleep(2)
    for ip, host in hosts.items():
        if host["profile"] != "server":
            peers = ",".join(sorted(set(hosts) - {ip}))
            start(
                *(ip, f"eval-{ip}", host["profile"], "--seed", str(host["seed"])),
                *("--duration", str(duration), "--servers", ",".join(servers), "--peers", peers),
            )
    time.sleep(duration + 5)
    docker("stop", "-t", "5", "eval-capture")
    stopped = time.time()
    for ip, host in hosts.items():
        if host["profile"] in ATTACKERS:
            host["attacks"] = read_attacks(docker("logs", f"eval-{ip}"), stopped)
    return subprocess.run(
        ("docker", "logs", "eval-capture"), capture_output=True, text=True, check=True
    ).stderr


def read_attacks(output, stopped):
    """Une el inicio y el fin de cada ataque; el último puede seguir en curso."""
    attacks = []
    for line in output.splitlines():
        event = json.loads(line)
        if "start" in event:
            attacks.append(event | {"end": stopped})
        else:
            attacks[-1] |= event
    return attacks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--duration", type=int, default=240)
    composition = parser.add_mutually_exclusive_group()
    composition.add_argument("--legitimate-only", action="store_true")
    composition.add_argument("--decisions", action="store_true")
    options = parser.parse_args()
    if options.decisions:
        groups = DECISIONS
    else:
        groups = LEGITIMATE | ({} if options.legitimate_only else ATTACKERS)

    docker("build", "-q", "-t", IMAGE, str(HERE / "lab"))
    hosts = plan_hosts(options.seed, groups)
    DATA.mkdir(exist_ok=True)
    remove_lab()
    with tempfile.TemporaryDirectory() as directory:
        try:
            summary = record(hosts, options.duration, directory)
        finally:
            remove_lab()
        with (
            open(f"{directory}/traffic.pcap", "rb") as source,
            gzip.GzipFile(DATA / f"{options.split}.pcap.gz", "wb", mtime=0) as target,
        ):
            shutil.copyfileobj(source, target)
    sessions = {"seed": options.seed, "duration_s": options.duration, "hosts": hosts}
    path = DATA / f"{options.split}.json"
    path.write_text(json.dumps(sessions, indent=2) + "\n", encoding="utf-8")
    print(summary.strip())


if __name__ == "__main__":
    main()
