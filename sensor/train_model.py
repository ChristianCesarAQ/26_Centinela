"""Entrena el detector con la línea base capturada por ``collect_baseline.py``.

El entrenamiento no es supervisado: solo utiliza tráfico normal y no requiere ejemplos
de ataques. La semilla fija hace reproducible el modelo a partir de los mismos datos.
La elección del modelo y de sus atributos se justifica en docs/evaluacion.md.
"""

import hashlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
from sklearn.mixture import GaussianMixture
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

BASELINE_PATH = Path(__file__).parent / "data" / "baseline.jsonl"
MODEL_PATH = Path(__file__).parent / "models" / "model.pkl"

# Miden cuánto explora un equipo. El volumen de tráfico queda fuera: distingue una descarga
# de una consulta, pero no un ataque del uso legítimo.
ATTRIBUTES = ("dst_ports_distinct", "dst_ips_distinct", "failed_connections")
COMPONENTS = 3
# Fracción de la línea base que se admite más allá del límite de lo normal.
ATYPICAL_FRACTION = 0.001
MIN_BASELINE_SAMPLES = 20


def load_baseline_vectors():
    """Carga la línea base e indica la línea exacta de cualquier dato inválido.

    Una muestra defectuosa detiene el entrenamiento; omitirla alteraría el modelo sin
    dejar constancia.
    """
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
                for feature in ATTRIBUTES:
                    value = row[feature]
                    if isinstance(value, bool):
                        raise ValueError(f"{feature} debe ser numérico")
                    value = float(value)
                    if not math.isfinite(value):
                        raise ValueError(f"{feature} debe ser finito")
                    values.append(value)
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
                raise ValueError(f"Baseline inválido en la línea {line_number}: {error}") from error

            vectors.append(values)

    if len(vectors) < MIN_BASELINE_SAMPLES:
        raise ValueError(
            f"Se necesitan al menos {MIN_BASELINE_SAMPLES} muestras válidas; "
            f"se encontraron {len(vectors)} en {BASELINE_PATH}"
        )

    return np.asarray(vectors, dtype=np.float64)


def fit(samples):
    """Ajusta el modelo a muestras normales, una fila por ventana.

    Una mezcla gaussiana describe varios comportamientos normales a la vez, como navegar o
    administrar equipos, y su verosimilitud sigue bajando al alejarse de todos ellos. Los
    atributos se comprimen con un logaritmo porque abarcan varios órdenes de magnitud.
    """
    model = make_pipeline(
        FunctionTransformer(np.log1p),
        StandardScaler(),
        GaussianMixture(COMPONENTS, reg_covar=1e-2, random_state=42),
    )
    model.fit(samples)
    likelihood = model.score_samples(samples)
    return {
        "model": model,
        "attributes": list(ATTRIBUTES),
        "typical": float(np.median(likelihood)),
        "limit": float(np.quantile(likelihood, ATYPICAL_FRACTION)),
        "baseline": np.asarray(samples),
    }


def train():
    """Entrena el modelo y lo guarda junto con sus atributos, su escala y su procedencia."""
    if not BASELINE_PATH.is_file():
        raise FileNotFoundError(f"No existe {BASELINE_PATH}. Ejecuta collect_baseline.py primero.")

    samples = load_baseline_vectors()
    print(f"Entrenando con {len(samples)} ventanas de línea base...")
    provenance = {
        "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "baseline_sha256": hashlib.sha256(BASELINE_PATH.read_bytes()).hexdigest(),
        "baseline_windows": len(samples),
    }

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(fit(samples) | provenance, MODEL_PATH)
    print(f"Modelo guardado en {MODEL_PATH}")


if __name__ == "__main__":
    train()
