"""Captura ventanas de tráfico normal para construir la línea base del detector.

Debe ejecutarse sin ataques en curso: el modelo aprenderá como normal todo lo que se
registre, y su calidad depende de que la muestra represente el uso real de la red.
"""

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from scapy.all import sniff

from features import FlowAggregator, WINDOW_SECONDS

OUTPUT_PATH = Path(__file__).parent / "data" / "baseline.jsonl"
INTERFACE = os.environ.get("SENSOR_INTERFACE", "br-vlancorp")


class BaselineCollector:
    """Guarda, como máximo, una muestra por IP en cada periodo de ventana.

    El agregador emite cada segundo ventanas que se solapan; almacenarlas todas
    repetiría los mismos paquetes y daría un peso excesivo a cada episodio.
    """

    def __init__(self, output_path=OUTPUT_PATH, window_seconds=10):
        self.output_path = Path(output_path)
        self.window_seconds = window_seconds
        self._next_sample_at = {}
        self.samples_saved = 0

    def on_window_update(self, src_ip, vector, _target_vectors):
        now = time.monotonic()
        next_sample_at = self._next_sample_at.get(src_ip)

        if next_sample_at is None:
            self._next_sample_at[src_ip] = now + self.window_seconds
            return

        if now < next_sample_at:
            return

        row = {
            "captured_at_utc": datetime.now(timezone.utc).isoformat(),
            "src_ip": src_ip,
            **vector,
        }
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        with self.output_path.open("a", encoding="utf-8") as baseline_file:
            baseline_file.write(json.dumps(row) + "\n")

        self.samples_saved += 1
        self._next_sample_at[src_ip] = now + self.window_seconds
        print(f"[baseline] guardada muestra de {src_ip}: {vector}")


def main():
    collector = BaselineCollector(window_seconds=WINDOW_SECONDS)
    aggregator = FlowAggregator(collector.on_window_update)

    print(
        f"Recolectando tráfico normal en {INTERFACE}; "
        f"las muestras se guardan en {OUTPUT_PATH}. Ctrl+C para detener."
    )
    aggregator.start()
    try:
        sniff(iface=INTERFACE, prn=aggregator.handle_packet, store=False)
    except KeyboardInterrupt:
        print("\nRecolección detenida.")
    finally:
        aggregator.stop()
    print(f"Muestras guardadas en esta ejecución: {collector.samples_saved}")


if __name__ == "__main__":
    main()
