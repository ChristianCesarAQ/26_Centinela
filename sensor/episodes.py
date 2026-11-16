def is_new_anomaly(previous, label, now, inactivity_seconds):
    return label == "ANOMALÍA" and (
        previous is None
        or previous[0] != "ANOMALÍA"
        or now - previous[1] >= inactivity_seconds
    )
