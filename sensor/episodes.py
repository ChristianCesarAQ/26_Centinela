"""Agrupación de la actividad anómala de cada origen en episodios."""

from dataclasses import dataclass


@dataclass
class _Episode:
    started: float
    last_seen: float
    last_alert: float | None = None
    alerted_reach: int = 0


class EpisodeTracker:
    """Decide cuándo una ventana anómala merece una alerta.

    Un episodio termina cuando el origen pasa ``inactivity_s`` sin anomalías. La primera
    alerta espera ``settle_s`` para que la evidencia no se limite al inicio del ataque.
    Después solo se repite si el alcance se multiplica por ``growth`` o al cabo de
    ``reminder_s``: de lo contrario, un ataque iniciado durante un episodio menor pasaría
    inadvertido.
    """

    def __init__(self, inactivity_s, settle_s, reminder_s, growth):
        self._inactivity_s = inactivity_s
        self._settle_s = settle_s
        self._reminder_s = reminder_s
        self._growth = growth
        self._episodes = {}

    def should_alert(self, src_ip, reach, now):
        """Registra una ventana anómala e indica si debe notificarse.

        ``reach`` mide el alcance de la actividad, en puertos y equipos contactados.
        """
        self._episodes = {
            ip: episode
            for ip, episode in self._episodes.items()
            if now - episode.last_seen < self._inactivity_s
        }
        episode = self._episodes.setdefault(src_ip, _Episode(started=now, last_seen=now))
        episode.last_seen = now
        # Con un alcance nulo, cualquier ventana posterior parecería un crecimiento.
        reach = max(1, reach)
        if episode.last_alert is None:
            due = now - episode.started >= self._settle_s
        else:
            due = (
                reach >= episode.alerted_reach * self._growth
                or now - episode.last_alert >= self._reminder_s
            )
        if due:
            episode.last_alert = now
            episode.alerted_reach = reach
        return due
