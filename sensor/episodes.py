"""Agrupación de ventanas anómalas consecutivas en un único episodio."""


def is_new_anomaly(previous, label, now, inactivity_seconds):
    """Indica si la ventana inicia un episodio y, por tanto, debe generar una alerta.

    ``previous`` es la última observación, ``(etiqueta, instante)``, o None. Un episodio
    termina cuando el tráfico vuelve a ser normal o cesa durante ``inactivity_seconds``;
    hasta entonces no se emiten más alertas.
    """
    return label == "ANOMALÍA" and (
        previous is None
        or previous[0] != "ANOMALÍA"
        or now - previous[1] >= inactivity_seconds
    )
