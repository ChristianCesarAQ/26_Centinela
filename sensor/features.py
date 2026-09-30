"""
features.py - Agregador de flujos de red por ventana deslizante

Agrupa los paquetes que captura el sensor en ventanas de duración fija,
por IP de origen, y calcula el vector de 6 atributos. Este vector es la entrada que usará el detector de anomalías
(Isolation Forest, sensor/model.py)
"""

import threading
from collections import defaultdict
from scapy.all import IP, TCP

WINDOW_SECONDS = 10


class FlowWindow:
    """Acumula estadisticas de un host (una IP origen) dentro de una ventana"""

    def __init__(self):
        self.dst_ports = set()
        self.dst_ips = set()
        self.syn_count = 0
        self.synack_count = 0
        self.pkt_count = 0
        self.total_bytes = 0

    def add_packet(self, packet):
        self.pkt_count += 1
        self.total_bytes += len(packet)

        if packet.haslayer(IP):
            self.dst_ips.add(packet[IP].dst)

        if packet.haslayer(TCP):
            self.dst_ports.add(packet[TCP].dport)
            flags = packet[TCP].flags
            # SYN activo y ACK apagado: intento de abrir una conexión nueva
            if flags & 0x02 and not flags & 0x10:
                self.syn_count += 1
            # SYN y ACK activos a la vez: respuesta SYN-ACK de un puerto abierto
            if flags & 0x02 and flags & 0x10:
                self.synack_count += 1

    def to_vector(self):
        mean_pkt_size = self.total_bytes / self.pkt_count if self.pkt_count else 0.0

        # Si no hubo ningún SYN-ACK, se reporta el conteo de SYN tal cual,
        # para no dividir entre cero (muchos SYN, casi ningún SYN-ACK)
        syn_ack_ratio = (
            self.syn_count /
            self.synack_count if self.synack_count else float(self.syn_count)
        )
        return {
            "dst_ports_distinct": len(self.dst_ports),
            "dst_ips_distinct": len(self.dst_ips),
            "syn_count": self.syn_count,
            "syn_ack_ratio": round(syn_ack_ratio, 3),
            "pkt_count": self.pkt_count,
            "mean_pkt_size": round(mean_pkt_size, 2),
        }


class FlowAggregator:
    """
    Mantiene una FlowWindow por IP origen y la cierra cada WINDOW_SECONDS,
    entregando el vector resultante a on_window_closed(src_ip, vector).
    """

    def __init__(self, on_window_closed, window_seconds=WINDOW_SECONDS):
        self.window_seconds = window_seconds
        self.on_window_closed = on_window_closed
        self._windows = defaultdict(FlowWindow)
        self._lock = threading.Lock()

    def start(self):
        self._schedule_flush()

    def handle_packet(self, packet):
        if not packet.haslayer(IP):
            return
        src_ip = packet[IP].src
        # Lock necesario: este método lo llama el hilo de sniff() de scapy,
        # mientras _flush() corre en un hilo aparte (el del Timer) cada 10s.
        # Sin el lock, ambos podrían escribir el mismo diccionario a la vez.
        with self._lock:
            self._windows[src_ip].add_packet(packet)

    def _schedule_flush(self):
        timer = threading.Timer(self.window_seconds, self._flush)
        timer.daemon = True
        timer.start()

    def _flush(self):
        with self._lock:
            windows, self._windows = self._windows, defaultdict(FlowWindow)

        for src_ip, window in windows.items():
            if window.pkt_count > 0:
                self.on_window_closed(src_ip, window.to_vector())

        self._schedule_flush()
