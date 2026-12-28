"""Inferencia con el modelo entrenado por ``train_model.py``."""

from pathlib import Path

import joblib
import numpy as np

MODEL_PATH = Path(__file__).parent / "models" / "model.pkl"

# Score de una ventana situada justo en el límite de lo normal. Coincide con el mínimo que
# la política considera relevante (PolicyConfig.medium_score_min en el backend).
ANOMALY_SCORE = 0.40

# Valores que casi toda la línea base respeta; superarlos es lo que se explica en la alerta.
USUAL_QUANTILE = 0.95
# Dos equipos son comparables si uno no contacta más de 1,5 veces los destinos del otro.
COMPARABLE_RATIO = 1.5
MIN_COMPARABLE_WINDOWS = 50

_bundle = None


def _load_bundle():
    """Carga el modelo en el primer uso y lo conserva durante la vida del proceso."""
    global _bundle

    if _bundle is None:
        if not MODEL_PATH.is_file():
            raise FileNotFoundError(
                f"No se encontró el modelo en {MODEL_PATH}. Entrénalo con train_model.py."
            )

        loaded = joblib.load(MODEL_PATH)
        required = {"model", "attributes", "typical", "limit", "baseline"}
        if not isinstance(loaded, dict) or not required <= loaded.keys():
            raise ValueError("El archivo del modelo no contiene el paquete esperado.")

        _bundle = loaded

    return _bundle


def score_vectors(vectors: list[dict], bundle: dict | None = None) -> list[dict[str, int | float]]:
    """Evalúa ventanas de tráfico, en el mismo orden en que se reciben.

    ``prediction`` sigue el convenio de scikit-learn: 1 es normal y -1, anomalía.
    ``score`` está en [0, 1) y crece con la distancia a la actividad normal: vale
    ``ANOMALY_SCORE`` en el límite y se acerca a 1 en los casos extremos. Expresa gravedad,
    no la probabilidad de un ataque. ``bundle`` permite evaluar un modelo sin guardarlo.
    """
    bundle = bundle or _load_bundle()
    try:
        values = [[float(vector[name]) for name in bundle["attributes"]] for vector in vectors]
    except KeyError as error:
        raise ValueError(f"Falta la característica {error.args[0]!r} en el vector.") from error

    results = []
    for likelihood in bundle["model"].score_samples(values):
        # 0 en una ventana típica y 1 en el límite de lo normal.
        distance = (bundle["typical"] - likelihood) / (bundle["typical"] - bundle["limit"])
        score = 1 - (1 - ANOMALY_SCORE) ** max(0.0, float(distance))
        results.append({"prediction": -1 if distance > 1 else 1, "score": score})
    return results


def score_vector(vector: dict) -> dict[str, int | float]:
    """Evalúa una sola ventana; véase ``score_vectors``."""
    return score_vectors([vector])[0]


def usual_max(vector: dict) -> dict[str, int]:
    """Valores máximos habituales con los que comparar una ventana, por atributo.

    Los puertos y las conexiones fallidas dependen de a cuántos equipos se contacta: cinco
    fallos son corrientes al revisar quince equipos y extraños al usar uno. Por eso se comparan
    con ventanas de alcance parecido. No reproducen el cálculo del modelo, que valora los
    atributos en conjunto: una ventana puede ser anómala sin superar ninguno.
    """
    bundle = _load_bundle()
    baseline, attributes = bundle["baseline"], bundle["attributes"]
    targets = baseline[:, attributes.index("dst_ips_distinct")]
    observed = vector["dst_ips_distinct"]
    comparable = baseline[
        (targets >= observed / COMPARABLE_RATIO) & (targets <= observed * COMPARABLE_RATIO)
    ]
    if len(comparable) < MIN_COMPARABLE_WINDOWS:
        comparable = baseline
    limits = dict(zip(attributes, np.quantile(comparable, USUAL_QUANTILE, axis=0), strict=True))
    limits["dst_ips_distinct"] = np.quantile(targets, USUAL_QUANTILE)
    return {name: int(value) for name, value in limits.items()}
