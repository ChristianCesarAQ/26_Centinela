"""Exporta las alertas que emitiría el sensor en una grabación, con su etiqueta.

Uso: scripts/export-alerts.sh <partición>

El backend las usa para evaluar las decisiones del agente sin repetir la captura. Los ataques
se puntúan con el modelo de producción. Como este apenas alerta de actividad legítima, los casos
legítimos proceden de un modelo entrenado sin equipos de administración: reproduce el
despliegue en una red cuya línea base está incompleta.
"""

import argparse
import json
import sys

import numpy as np

from evaluation import replay
from evaluation.metrics import alerts_of
from model import score_vectors
from train_model import ATTRIBUTES, fit


def incomplete_model():
    training = replay.load("train")
    return fit(
        np.array(
            [
                [float(window.vector[name]) for name in ATTRIBUTES]
                for window in training.windows
                if training.hosts[window.src_ip].profile != "admin"
            ]
        )
    )


def labelled_alerts(recording, *, attacks, bundle=None):
    windows = recording.windows
    results = score_vectors([window.vector for window in windows], bundle)
    start = windows[0].now
    return [
        {
            "source_ip": window.src_ip,
            "target_ip": window.main_target,
            "observed_s": round(window.now - start, 1),
            "score": round(score, 4),
            "features": window.vector,
            "profile": recording.hosts[window.src_ip].profile,
            "attack_s": round(window.attack.start - start, 1) if window.attack else None,
        }
        for window, score in alerts_of(windows, results)
        if (window.attack is not None) == attacks
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split")
    recording = replay.load(parser.parse_args().split)
    alerts = labelled_alerts(recording, attacks=True)
    alerts += labelled_alerts(recording, attacks=False, bundle=incomplete_model())
    json.dump({"alerts": alerts}, sys.stdout, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
