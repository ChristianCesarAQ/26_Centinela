"""Detectores que se comparan.

Todos reciben una lista de ventanas y devuelven, para cada una, el mismo resultado que
``model.score_vectors``.
"""

from model import score_vectors
from train_model import ATTRIBUTES


def current_model(_training):
    """Modelo que utiliza el sensor."""
    return score_vectors


def threshold_rule(training):
    """Regla de referencia: supera el máximo normal de algún atributo del modelo.

    Dispone de la misma información que el modelo, solo tráfico legítimo, de modo que la
    comparación mide lo que aporta el aprendizaje automático.
    """
    limits = {name: max(vector[name] for vector in training) for name in ATTRIBUTES}

    def detect(vectors):
        exceeded = [
            any(vector[name] > limit for name, limit in limits.items()) for vector in vectors
        ]
        return [
            {"prediction": -1 if anomalous else 1, "score": float(anomalous)}
            for anomalous in exceeded
        ]

    detect.description = ", ".join(f"{name} > {limit}" for name, limit in limits.items())
    return detect


DETECTORS = {"modelo": current_model, "regla simple": threshold_rule}
