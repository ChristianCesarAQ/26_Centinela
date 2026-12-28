"""Convierte la partición ``train`` en la línea base del sensor.

Uso: scripts/export-baseline.sh

En una red propia, la línea base se captura con ``collect_baseline.py``.
"""

import json
import sys

from evaluation import replay
from train_model import ATTRIBUTES


def main():
    for window in replay.load("train").windows:
        row = {"src_ip": window.src_ip} | {name: window.vector[name] for name in ATTRIBUTES}
        sys.stdout.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main()
