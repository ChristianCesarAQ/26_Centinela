"""Compara los detectores sobre una partición y muestra sus métricas.

Uso: scripts/evaluate-detector.sh [partición] [--json]

La partición ``test`` se reserva para la medición final: usarla para decidir inflaría los
resultados.
"""

import argparse
import json

from evaluation import replay
from evaluation.detectors import DETECTORS
from evaluation.metrics import evaluate

PROFILE_NAMES = {
    "admin": "administración",
    "backup": "copia de seguridad",
    "download": "descargas",
    "office": "navegación",
    "server": "servidor",
    "service": "cliente de API",
    "fast_scan": "escaneo rápido",
    "slow_scan": "escaneo lento",
    "sweep": "barrido de red",
}


def _format(value):
    return "—" if value is None else f"{value:g}"


def report(name, metrics):
    windows, false_alerts = metrics["windows"], metrics["false_alerts"]
    print(f"\n{name}")
    print(
        f"  ventanas        precisión {_format(windows['precision'])}"
        f" · recall {_format(windows['recall'])} · F1 {_format(windows['f1'])}"
        f" · falsos positivos {_format(windows['false_positive_rate'])}"
    )
    for kind, attack in metrics["attacks"].items():
        delay = attack["median_delay_s"]
        print(
            f"  {PROFILE_NAMES[kind]:<16}{attack['detected']}/{attack['total']} detectados"
            + (f" · {delay} s de mediana" if delay is not None else "")
        )
    print(
        f"  falsas alarmas  {false_alerts['total']}"
        f" · {_format(false_alerts['per_host_hour'])} por equipo y hora"
        f" · {false_alerts['autonomous']} con score de aislamiento autónomo"
    )
    affected = [
        f"{PROFILE_NAMES[profile]} {count['affected']}/{count['hosts']}"
        for profile, count in false_alerts["by_profile"].items()
        if count["affected"]
    ]
    if affected:
        print(f"  equipos con falsas alarmas: {', '.join(affected)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", nargs="?", default="validation")
    parser.add_argument("--json", action="store_true", help="muestra las métricas en JSON")
    options = parser.parse_args()

    training = [window.vector for window in replay.load("train").windows]
    recording = replay.load(options.split)
    vectors = [window.vector for window in recording.windows]
    results = {}
    for name, build in DETECTORS.items():
        detect = build(training)
        results[name] = evaluate(recording, detect(vectors))
        if not options.json:
            report(name, results[name])
            if hasattr(detect, "description"):
                print(f"  criterio: {detect.description}")
    if options.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
