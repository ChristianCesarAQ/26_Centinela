"""Carga el Isolation Forest entrenado y puntúa vectores del sensor."""

from pathlib import Path

import joblib

MODEL_PATH = Path(__file__).parent / "models" / "model.pkl"

_bundle = None


def _load_bundle():
    global _bundle

    if _bundle is None:
        if not MODEL_PATH.is_file():
            raise FileNotFoundError(
                f"No se encontró el modelo en {MODEL_PATH}. "
                "Entrena el modelo y coloca model.pkl en sensor/models/."
            )

        loaded = joblib.load(MODEL_PATH)
        if not isinstance(loaded, dict):
            raise ValueError(
                "El archivo del modelo no contiene el paquete esperado.")

        if "model" not in loaded or "feature_order" not in loaded:
            raise ValueError(
                "El paquete del modelo debe incluir 'model' y 'feature_order'."
            )

        _bundle = loaded

    return _bundle


def score_vector(vector: dict) -> dict[str, int | float]:
    """Devuelve la predicción y el score de una ventana del sensor.

    prediction: 1 = normal; -1 = anomalía.
    score: puntuación de anomalía en [0, 1]; valores más altos indican más anomalía
    """
    bundle = _load_bundle()
    feature_order = bundle["feature_order"]

    try:
        values = [float(vector[name]) for name in feature_order]
    except KeyError as error:
        raise ValueError(
            f"Falta la característica {error.args[0]!r} en el vector."
        ) from error

    model = bundle["model"]
    prediction = int(model.predict([values])[0])
    raw_score = float(model.score_samples([values])[0])
    score = min(max(-raw_score, 0.0), 1.0)

    return {"prediction": prediction, "score": score}
