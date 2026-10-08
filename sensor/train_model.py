"""Entrena Isolation Forest con el baseline generado por collect_baseline.py"""

import json
import math
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

BASELINE_PATH = Path(__file__).parent / "data" / "baseline.jsonl"
MODEL_PATH = Path(__file__).parent / "models" / "model.pkl"

FEATURE_ORDER = (
    "dst_ports_distinct",
    "dst_ips_distinct",
    "syn_count",
    "syn_ack_ratio",
    "pkt_count",
    "mean_pkt_size",
)
MIN_BASELINE_SAMPLES = 20


def load_baseline_vectors():
    vectors = []
    with BASELINE_PATH.open(encoding="utf-8") as baseline_file:
        for line_number, line in enumerate(baseline_file, start=1):
            if not line.strip():
                continue

            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("cada línea debe contener un objeto JSON")

                values = []
                for feature in FEATURE_ORDER:
                    value = row[feature]
                    if isinstance(value, bool):
                        raise ValueError(f"{feature} debe ser numérico")
                    value = float(value)
                    if not math.isfinite(value):
                        raise ValueError(f"{feature} debe ser finito")
                    values.append(value)
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
                raise ValueError(
                    f"Baseline inválido en la línea {line_number}: {error}"
                ) from error

            vectors.append(values)

    if len(vectors) < MIN_BASELINE_SAMPLES:
        raise ValueError(
            f"Se necesitan al menos {MIN_BASELINE_SAMPLES} muestras válidas; "
            f"se encontraron {len(vectors)} en {BASELINE_PATH}"
        )

    return np.asarray(vectors, dtype=np.float64)


def train():
    if not BASELINE_PATH.is_file():
        raise FileNotFoundError(
            f"No existe {BASELINE_PATH}. Ejecuta collect_baseline.py primero."
        )

    samples = load_baseline_vectors()
    print(f"Entrenando con {len(samples)} ventanas de línea base...")

    model = IsolationForest(
        n_estimators=100,
        max_samples=min(256, len(samples)),
        contamination=0.01,
        random_state=42,
    )
    model.fit(samples)

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {"model": model, "feature_order": list(FEATURE_ORDER)},
        MODEL_PATH,
    )
    print(f"Modelo guardado en {MODEL_PATH}")


if __name__ == "__main__":
    train()
