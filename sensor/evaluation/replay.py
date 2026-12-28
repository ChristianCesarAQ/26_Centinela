"""Reproduce una grabación con el mismo código de ventanas que usa el sensor."""

import gzip
import json
from dataclasses import dataclass
from pathlib import Path

from scapy.all import PcapReader

from features import SLIDE_SECONDS, WINDOW_SECONDS, FlowAggregator

DATA = Path(__file__).parent / "data"


@dataclass(frozen=True)
class Attack:
    kind: str
    start: float
    end: float


@dataclass(frozen=True)
class Host:
    profile: str
    attacks: tuple[Attack, ...] = ()


@dataclass(frozen=True)
class Window:
    """Atributos de un origen al terminar una ventana y ataque que contiene, si lo hay."""

    now: float
    src_ip: str
    vector: dict
    main_target: str
    attack: Attack | None


@dataclass(frozen=True)
class Recording:
    hosts: dict[str, Host]
    windows: list[Window]
    duration_s: float


def load(split):
    """Carga una partición por su nombre."""
    hosts = _load_hosts(DATA / f"{split}.json")
    with gzip.open(DATA / f"{split}.pcap.gz") as capture:
        packets = ((float(packet.time), packet) for packet in PcapReader(capture))
        return replay(packets, hosts)


def _load_hosts(path):
    return {
        ip: Host(
            host["profile"],
            tuple(
                Attack(host["profile"], attack["start"], attack["end"])
                for attack in host.get("attacks", ())
            ),
        )
        for ip, host in json.loads(path.read_text(encoding="utf-8"))["hosts"].items()
    }


def replay(packets, hosts):
    """Emite las ventanas de ``packets``, pares ``(instante, paquete)`` en orden."""
    aggregator = FlowAggregator(on_window_update=None)
    windows = []
    started = tick = now = None

    def emit(until):
        for src_ip, vector, main_target in aggregator.snapshot(until):
            # El equipo anfitrión y otras direcciones ajenas a la grabación no tienen etiqueta.
            if src_ip in hosts:
                attack = _attack_during(hosts[src_ip], until - WINDOW_SECONDS, until)
                windows.append(Window(until, src_ip, vector, main_target, attack))

    for now, packet in packets:
        if tick is None:
            started, tick = now, now + SLIDE_SECONDS
        while now >= tick:
            emit(tick)
            tick += SLIDE_SECONDS
        aggregator.handle_packet(packet, now)
    if tick is None:
        raise ValueError("La grabación no contiene paquetes")
    emit(tick)
    return Recording(hosts, windows, now - started)


def _attack_during(host, start, end):
    """Ataque más reciente que coincide con el intervalo."""
    return next(
        (
            attack
            for attack in reversed(host.attacks)
            if attack.start <= end and attack.end >= start
        ),
        None,
    )
