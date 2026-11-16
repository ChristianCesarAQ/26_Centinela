"""
Agrega por IP de origen los paquetes recibidos durante una ventana deslizante.
Cada segundo emite los seis atributos calculados sobre los últimos 10 segundos
"""

import threading
import time
from collections import Counter, defaultdict, deque
from scapy.all import IP, TCP

WINDOW_SECONDS = 10
SLIDE_SECONDS = 1


class FlowWindow:
    """Mantiene las estadísticas de una IP origen dentro de una ventana móvil"""

    def __init__(self):
        self._packets = deque()
        self._dst_ports = Counter()
        self._dst_ips = Counter()
        self.syn_count = 0
        self.synack_count = 0
        self.pkt_count = 0
        self.total_bytes = 0
        self._target_packets = Counter()
        self._target_bytes = Counter()
        self._target_ports = defaultdict(Counter)
        self._target_syn = Counter()
        self._target_synack = Counter()

    def add_packet(self, packet, timestamp=None):
        if timestamp is None:
            timestamp = time.monotonic()

        dst_ip = packet[IP].dst if packet.haslayer(IP) else None
        dst_port = None
        is_syn = False
        is_synack = False

        if packet.haslayer(TCP):
            dst_port = packet[TCP].dport
            flags = packet[TCP].flags
            # SYN sin ACK: intento de iniciar una conexión.
            is_syn = bool(flags & 0x02 and not flags & 0x10)
            # SYN con ACK: respuesta a un intento de conexión.
            is_synack = bool(flags & 0x02 and flags & 0x10)

        packet_size = len(packet)
        self._packets.append(
            (timestamp, packet_size, dst_ip, dst_port, is_syn, is_synack)
        )
        self.pkt_count += 1
        self.total_bytes += packet_size

        if dst_ip is not None:
            self._dst_ips[dst_ip] += 1
            self._target_packets[dst_ip] += 1
            self._target_bytes[dst_ip] += packet_size

        if dst_port is not None:
            self._dst_ports[dst_port] += 1
            if dst_ip is not None:
                self._target_ports[dst_ip][dst_port] += 1
        self.syn_count += is_syn
        self.synack_count += is_synack
        if dst_ip is not None:
            self._target_syn[dst_ip] += is_syn
            self._target_synack[dst_ip] += is_synack

    def expire_before(self, cutoff):
        """Retira paquetes anteriores al inicio de la ventana activa"""
        while self._packets and self._packets[0][0] < cutoff:
            _, packet_size, dst_ip, dst_port, is_syn, is_synack = (
                self._packets.popleft()
            )
            self.pkt_count -= 1
            self.total_bytes -= packet_size
            self.syn_count -= is_syn
            self.synack_count -= is_synack

            if dst_ip is not None:
                self._dst_ips[dst_ip] -= 1
                if self._dst_ips[dst_ip] == 0:
                    del self._dst_ips[dst_ip]
                self._target_packets[dst_ip] -= 1
                self._target_bytes[dst_ip] -= packet_size
                self._target_syn[dst_ip] -= is_syn
                self._target_synack[dst_ip] -= is_synack

            if dst_port is not None:
                self._dst_ports[dst_port] -= 1
                if self._dst_ports[dst_port] == 0:
                    del self._dst_ports[dst_port]
                if dst_ip is not None:
                    self._target_ports[dst_ip][dst_port] -= 1
                    if self._target_ports[dst_ip][dst_port] == 0:
                        del self._target_ports[dst_ip][dst_port]

            if dst_ip is not None and self._target_packets[dst_ip] == 0:
                del self._target_packets[dst_ip]
                del self._target_bytes[dst_ip]
                del self._target_syn[dst_ip]
                del self._target_synack[dst_ip]
                del self._target_ports[dst_ip]

    def to_vector(self):
        mean_pkt_size = self.total_bytes / self.pkt_count if self.pkt_count else 0.0

        # Si no hubo ningún SYN-ACK, se reporta el conteo de SYN tal cual,
        # para no dividir entre cero (muchos SYN, casi ningún SYN-ACK)
        syn_ack_ratio = (
            self.syn_count /
            self.synack_count if self.synack_count else float(self.syn_count)
        )
        return {
            "dst_ports_distinct": len(self._dst_ports),
            "dst_ips_distinct": len(self._dst_ips),
            "syn_count": self.syn_count,
            "syn_ack_ratio": round(syn_ack_ratio, 3),
            "pkt_count": self.pkt_count,
            "mean_pkt_size": round(mean_pkt_size, 2),
        }

    def to_target_vectors(self):
        """Devuelve evidencia separada por destino, manteniendo el score por origen."""
        target_vectors = {}
        for dst_ip, pkt_count in self._target_packets.items():
            syn_count = self._target_syn[dst_ip]
            synack_count = self._target_synack[dst_ip]
            syn_ack_ratio = (
                syn_count / synack_count if synack_count else float(syn_count)
            )
            target_vectors[dst_ip] = {
                "dst_ports_distinct": len(self._target_ports[dst_ip]),
                "dst_ips_distinct": 1,
                "syn_count": syn_count,
                "syn_ack_ratio": round(syn_ack_ratio, 3),
                "pkt_count": pkt_count,
                "mean_pkt_size": round(
                    self._target_bytes[dst_ip] / pkt_count, 2
                ),
            }
        return target_vectors


class FlowAggregator:
    """
    Mantiene una ventana móvil por IP origen y emite sus vectores periódicamente
    """

    def __init__(
        self,
        on_window_update,
        window_seconds=WINDOW_SECONDS,
        slide_seconds=SLIDE_SECONDS,
    ):
        if window_seconds <= 0:
            raise ValueError("window_seconds debe ser mayor que cero")
        if slide_seconds <= 0 or slide_seconds > window_seconds:
            raise ValueError(
                "slide_seconds debe ser mayor que cero y no superar window_seconds"
            )

        self.window_seconds = window_seconds
        self.slide_seconds = slide_seconds
        self.on_window_update = on_window_update
        self._windows = defaultdict(FlowWindow)
        self._lock = threading.Lock()
        self._timer = None
        self._running = False

    def start(self):
        with self._lock:
            if self._running:
                return
            self._running = True
        self._schedule_flush()

    def stop(self):
        with self._lock:
            self._running = False
            timer = self._timer
            self._timer = None
        if timer is not None:
            timer.cancel()

    def handle_packet(self, packet):
        if not packet.haslayer(IP):
            return
        src_ip = packet[IP].src
        timestamp = time.monotonic()
        with self._lock:
            self._windows[src_ip].add_packet(packet, timestamp)

    def _schedule_flush(self):
        timer = threading.Timer(self.slide_seconds, self._flush)
        timer.daemon = True
        with self._lock:
            if not self._running:
                return
            self._timer = timer
        timer.start()

    def _flush(self):
        now = time.monotonic()
        cutoff = now - self.window_seconds
        updates = []

        try:
            with self._lock:
                for src_ip, window in list(self._windows.items()):
                    window.expire_before(cutoff)
                    if window.pkt_count:
                        updates.append(
                            (src_ip, window.to_vector(), window.to_target_vectors())
                        )
                    else:
                        del self._windows[src_ip]

            for src_ip, vector, target_vectors in updates:
                self.on_window_update(src_ip, vector, target_vectors)
        finally:
            self._schedule_flush()
