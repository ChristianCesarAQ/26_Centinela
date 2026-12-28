"""Métricas de un detector sobre una grabación etiquetada."""

import contextlib
import io
from collections import Counter, defaultdict
from statistics import median

from sensor import Detector

# Score a partir del cual la política admite un aislamiento sin aprobación humana
# (PolicyConfig.high_score_min en el backend).
AUTONOMOUS_SCORE = 0.70


class _AlertLog:
    """Sustituye al cliente del backend y anota la ventana de cada alerta."""

    def __init__(self):
        self.window = None
        self.alerts = []

    def send(self, _src_ip, _target, _vector, score, _usual):
        self.alerts.append((self.window, score))


def alerts_of(windows, results):
    """Alertas que emitiría el sensor, con su lógica real de episodios."""
    log = _AlertLog()
    scores = iter(results)
    detector = Detector(
        log,
        score=lambda _vector: next(scores),
        clock=lambda: log.window.now,
        usual=lambda _vector: None,
    )
    with contextlib.redirect_stdout(io.StringIO()):
        for window in windows:
            log.window = window
            detector.on_window_update(window.src_ip, window.vector, window.main_target)
    return log.alerts


def evaluate(recording, results):
    """Resume la calidad por ventanas, por ataques y en falsas alarmas."""
    windows = recording.windows
    outcomes = Counter(
        (window.attack is not None, result["prediction"] == -1)
        for window, result in zip(windows, results, strict=True)
    )
    hits, misses = outcomes[True, True], outcomes[True, False]
    false_hits = outcomes[False, True]
    precision = _ratio(hits, hits + false_hits)
    recall = _ratio(hits, hits + misses)

    alerts = alerts_of(windows, results)
    false_alerts = [(window, score) for window, score in alerts if window.attack is None]
    hours = _legitimate_hours(recording)
    return {
        "windows": {
            "total": len(windows),
            "precision": precision,
            "recall": recall,
            "f1": _ratio(2 * hits, 2 * hits + false_hits + misses),
            "false_positive_rate": _ratio(false_hits, false_hits + outcomes[False, False]),
        },
        "attacks": _attack_summary(recording, alerts),
        "false_alerts": {
            "total": len(false_alerts),
            "per_host_hour": _ratio(len(false_alerts), sum(hours.values())),
            "autonomous": sum(score >= AUTONOMOUS_SCORE for _, score in false_alerts),
            "by_profile": _hosts_with_false_alerts(recording, false_alerts),
        },
    }


def _attack_summary(recording, alerts):
    delays = defaultdict(dict)
    for window, _ in alerts:
        if window.attack is not None:
            key = (window.src_ip, window.attack.start)
            delays[window.attack.kind].setdefault(key, window.now - window.attack.start)
    total = Counter(attack.kind for host in recording.hosts.values() for attack in host.attacks)
    return {
        kind: {
            "total": count,
            "detected": len(delays[kind]),
            "median_delay_s": round(median(delays[kind].values()), 1) if delays[kind] else None,
        }
        for kind, count in sorted(total.items())
    }


def _legitimate_hours(recording):
    """Horas de actividad legítima por equipo, sin los intervalos de ataque."""
    return {
        ip: max(0.0, recording.duration_s - sum(a.end - a.start for a in host.attacks)) / 3600
        for ip, host in recording.hosts.items()
    }


def _hosts_with_false_alerts(recording, false_alerts):
    """Equipos con alguna falsa alarma sobre el total de su perfil."""
    affected = Counter(recording.hosts[ip].profile for ip in {w.src_ip for w, _ in false_alerts})
    total = Counter(host.profile for host in recording.hosts.values())
    return {
        profile: {"hosts": count, "affected": affected[profile]}
        for profile, count in sorted(total.items())
    }


def _ratio(part, whole):
    return round(part / whole, 3) if whole else None
