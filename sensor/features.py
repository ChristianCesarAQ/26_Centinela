"""Extracción de características de tráfico mediante ventanas deslizantes.

Los paquetes se agrupan por IP de origen y, a cada paso, se emiten los atributos de la
ventana. Los contadores se actualizan al entrar y salir cada paquete, de modo que
el coste no depende de recorrer la ventana completa.
"""

import threading
import time
from collections import Counter, defaultdict, deque

from scapy.all import ICMP, IP, TCP

WINDOW_SECONDS = 10
SLIDE_SECONDS = 1

ICMP_ECHO_REQUEST = 8


class FlowWindow:
    """Actividad de una IP de origen durante la ventana.

    Solo cuenta lo que el origen inicia. Las respuestas de un equipo escaneado alcanzan
    tantos puertos como el propio escaneo y, si se contaran, harían pasar a la víctima por
    atacante.
    """

    def __init__(self):
        self._packets = deque()
        self._dst_ports = Counter()
        self._dst_packets = Counter()
        self._dst_ip_ports = defaultdict(Counter)
        self.syn_count = 0
        self.synack_count = 0
        self.pkt_count = 0
        self.total_bytes = 0

    def add_packet(self, packet, timestamp=None):
        if timestamp is None:
            timestamp = time.monotonic()

        # Los demás mensajes ICMP responden a otro equipo o notifican un error.
        if packet.haslayer(ICMP) and packet[ICMP].type != ICMP_ECHO_REQUEST:
            return

        dst_ip = packet[IP].dst
        dst_port = None
        is_syn = False
        is_synack = False

        if packet.haslayer(TCP):
            flags = packet[TCP].flags
            syn, rst, ack = flags & 0x02, flags & 0x04, flags & 0x10
            # Un RST rechaza o cierra una conexión, pero nunca la inicia.
            if rst:
                return
            is_syn = bool(syn and not ack)
            is_synack = bool(syn and ack)
            # Todo paquete posterior al primero lleva ACK. Los que no lo llevan abren una
            # conexión o sondean el puerto (escaneos SYN, FIN, NULL y Xmas).
            if not ack:
                dst_port = packet[TCP].dport

        # En una captura que solo guarda cabeceras, len() devuelve los bytes conservados.
        packet_size = packet.wirelen or len(packet)
        self._packets.append((timestamp, packet_size, dst_ip, dst_port, is_syn, is_synack))
        self.pkt_count += 1
        self.total_bytes += packet_size
        self.syn_count += is_syn
        self.synack_count += is_synack
        self._dst_packets[dst_ip] += 1
        if dst_port is not None:
            self._dst_ports[dst_port] += 1
            self._dst_ip_ports[dst_ip][dst_port] += 1

    def expire_before(self, cutoff):
        """Descuenta los paquetes anteriores a ``cutoff``.

        Las entradas que llegan a cero se eliminan: el número de claves es el recuento de
        puertos y destinos distintos, y conservarlas lo falsearía.
        """
        while self._packets and self._packets[0][0] < cutoff:
            _, packet_size, dst_ip, dst_port, is_syn, is_synack = self._packets.popleft()
            self.pkt_count -= 1
            self.total_bytes -= packet_size
            self.syn_count -= is_syn
            self.synack_count -= is_synack
            _discount(self._dst_packets, dst_ip)
            if dst_port is not None:
                _discount(self._dst_ports, dst_port)
                _discount(self._dst_ip_ports[dst_ip], dst_port)
                if not self._dst_ip_ports[dst_ip]:
                    del self._dst_ip_ports[dst_ip]

    def to_vector(self):
        """Devuelve los atributos que evalúa el detector."""
        mean_pkt_size = self.total_bytes / self.pkt_count if self.pkt_count else 0.0

        # Sin SYN-ACK el cociente no está definido. Se usa el número de SYN, que equivale
        # a suponer una única respuesta y crece con los intentos sin contestar.
        syn_ack_ratio = (
            self.syn_count / self.synack_count if self.synack_count else float(self.syn_count)
        )
        return {
            "dst_ports_distinct": len(self._dst_ports),
            "dst_ips_distinct": len(self._dst_packets),
            "syn_count": self.syn_count,
            "syn_ack_ratio": round(syn_ack_ratio, 3),
            "pkt_count": self.pkt_count,
            "mean_pkt_size": round(mean_pkt_size, 2),
        }

    def main_target(self):
        """Destino con más puertos contactados o, a igualdad, con más paquetes."""
        return max(
            self._dst_packets,
            key=lambda ip: (len(self._dst_ip_ports.get(ip, ())), self._dst_packets[ip]),
        )


def _discount(counter, key):
    counter[key] -= 1
    if counter[key] == 0:
        del counter[key]


class FlowAggregator:
    """Mantiene una ventana por IP de origen y publica sus atributos periódicamente.

    La captura y la emisión se ejecutan en hilos distintos y comparten las ventanas bajo
    un mismo bloqueo.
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
            raise ValueError("slide_seconds debe ser mayor que cero y no superar window_seconds")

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

    def handle_packet(self, packet, timestamp=None):
        if not packet.haslayer(IP):
            return
        src_ip = packet[IP].src
        if timestamp is None:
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

    def snapshot(self, now):
        """Devuelve ``(origen, atributos, destino principal)`` de cada ventana activa."""
        updates = []
        with self._lock:
            for src_ip, window in list(self._windows.items()):
                window.expire_before(now - self.window_seconds)
                if window.pkt_count:
                    updates.append((src_ip, window.to_vector(), window.main_target()))
                else:
                    del self._windows[src_ip]
        return updates

    def _flush(self):
        try:
            # La notificación se realiza fuera del bloqueo para que la puntuación del
            # modelo no detenga la captura de paquetes.
            for src_ip, vector, main_target in self.snapshot(time.monotonic()):
                self.on_window_update(src_ip, vector, main_target)
        finally:
            # Un error en el receptor no debe interrumpir los ciclos siguientes.
            self._schedule_flush()
