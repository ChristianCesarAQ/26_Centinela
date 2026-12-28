"""Detectores que se comparan.

Todos reciben una lista de ventanas y devuelven, para cada una, el mismo resultado que
``model.score_vectors``.
"""

from model import score_vectors


def current_model(_training):
    """Modelo que utiliza el sensor."""
    return score_vectors


def threshold_rule(training):
    """Regla de referencia: más puertos o más destinos que en cualquier ventana normal.

    Dispone de la misma información que el modelo, solo tráfico legítimo, de modo que la
    comparación mide lo que aporta el aprendizaje automático.
    """
    limits = {
        name: max(vector[name] for vector in training)
        for name in ("dst_ports_distinct", "dst_ips_distinct")
    }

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


DETECTORS = {"modelo actual": current_model, "regla simple": threshold_rule}
