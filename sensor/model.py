"""Inferencia con el modelo Isolation Forest entrenado por ``train_model.py``."""

from pathlib import Path

import joblib

MODEL_PATH = Path(__file__).parent / "models" / "model.pkl"

_bundle = None


def _load_bundle():
    """Carga el modelo en el primer uso y lo conserva durante la vida del proceso."""
    global _bundle

    if _bundle is None:
        if not MODEL_PATH.is_file():
            raise FileNotFoundError(
                f"No se encontró el modelo en {MODEL_PATH}. "
                "Entrena el modelo y coloca model.pkl en sensor/models/."
            )

        loaded = joblib.load(MODEL_PATH)
        if not isinstance(loaded, dict):
            raise ValueError("El archivo del modelo no contiene el paquete esperado.")

        if "model" not in loaded or "feature_order" not in loaded:
            raise ValueError("El paquete del modelo debe incluir 'model' y 'feature_order'.")

        _bundle = loaded

    return _bundle


def score_vectors(vectors: list[dict]) -> list[dict[str, int | float]]:
    """Evalúa ventanas de tráfico, en el mismo orden en que se reciben.

    ``prediction`` sigue el convenio de scikit-learn: 1 es normal y -1, anomalía.
    ``score`` está en [0, 1] y crece con la rareza de la ventana; es una medida relativa a
    la línea base, no la probabilidad de un ataque.
    """
    bundle = _load_bundle()
    try:
        values = [[float(vector[name]) for name in bundle["feature_order"]] for vector in vectors]
    except KeyError as error:
        raise ValueError(f"Falta la característica {error.args[0]!r} en el vector.") from error

    model = bundle["model"]
    # score_samples devuelve valores negativos, menores cuanto más anómala es la muestra.
    return [
        {"prediction": int(prediction), "score": min(max(-float(raw_score), 0.0), 1.0)}
        for prediction, raw_score in zip(
            model.predict(values), model.score_samples(values), strict=True
        )
    ]


def score_vector(vector: dict) -> dict[str, int | float]:
    """Evalúa una sola ventana; véase ``score_vectors``."""
    return score_vectors([vector])[0]
