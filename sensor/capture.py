"""Captura de tráfico en la interfaz vigilada."""

from scapy.all import conf, sniff

from config import CAPTURE_FILTER, INTERFACE

# Con los 64 KiB que Scapy reserva por defecto, el kernel descarta la mayor parte de un
# escaneo rápido y el sensor subestima su alcance.
BUFFER_BYTES = 4 * 1024 * 1024


def capture(handle_packet):
    """Entrega cada paquete a ``handle_packet`` hasta que se interrumpe el proceso."""
    conf.bufsize = BUFFER_BYTES
    sniff(iface=INTERFACE, filter=CAPTURE_FILTER, prn=handle_packet, store=False)
