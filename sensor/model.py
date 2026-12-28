"""Inferencia con el modelo entrenado por ``train_model.py``."""

from pathlib import Path

import joblib

MODEL_PATH = Path(__file__).parent / "models" / "model.pkl"

# Score de una ventana situada justo en el límite de lo normal. Coincide con el mínimo que
# la política considera relevante (PolicyConfig.medium_score_min en el backend).
ANOMALY_SCORE = 0.40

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
        required = {"model", "attributes", "typical", "limit"}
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
