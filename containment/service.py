"""Ejecución de las órdenes verificadas y ciclo de vida de las contenciones."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from mechanism import Mechanism, MechanismError
from orders import IsolateOrder, KeepOrder, Order
from registry import Containment, Registry, State

log = logging.getLogger("containment.service")


class OrderRejected(Exception):
    """La orden es auténtica, pero el servicio no permite ejecutarla."""


class UnknownContainment(Exception):
    """El registro no contiene la contención indicada."""


class ContainmentService:
    """Aplica las órdenes y termina las contenciones vencidas.

    Repetir una orden devuelve el estado de su contención sin ejecutarla otra vez. El
    emisor puede así reintentar cuando no recibió respuesta.

    ``simulate`` solo afecta a los aislamientos nuevos: un equipo aislado de verdad se
    libera aunque después se active la simulación.
    """

    def __init__(
        self,
        registry: Registry,
        mechanism: Mechanism,
        isolatable: frozenset[str],
        *,
        simulate: bool,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._registry = registry
        self._mechanism = mechanism
        self._isolatable = isolatable
        self._clock = clock
        # Las órdenes y la revisión periódica no pueden actuar a la vez sobre un equipo.
        self._lock = threading.Lock()
        self.simulate = simulate

    def get(self, containment_id: str) -> Containment:
        with self._lock:
            return self._find(containment_id)

    def apply(self, order: Order) -> Containment:
        with self._lock:
            if isinstance(order, IsolateOrder):
                return self._isolate(order)
            containment = self._find(order.containment)
            if containment.state is not State.ISOLATED:
                return containment
            if isinstance(order, KeepOrder):
                return self._registry.save(containment.update(expires_at=None))
            return self._release(containment, State.RELEASED)

    def review(self) -> None:
        """Actualiza las contenciones activas; un fallo se reintenta en la siguiente revisión."""
        with self._lock:
            for containment in self._registry.active():
                try:
                    self._review(containment)
                except MechanismError as error:
                    log.warning("Contención de %s sin revisar: %s", containment.ip, error)

    def _isolate(self, order: IsolateOrder) -> Containment:
        existing = self._registry.get(order.containment)
        if existing is not None:
            if existing.ip != order.ip:
                raise OrderRejected("El identificador pertenece a otra contención")
            return existing
        if order.ip not in self._isolatable:
            raise OrderRejected("El equipo está protegido o no está registrado")
        if any(active.ip == order.ip for active in self._registry.active()):
            raise OrderRejected("El equipo ya está aislado")

        containment = Containment(
            id=order.containment,
            ip=order.ip,
            ttl_min=order.ttl_min,
            simulated=self.simulate,
            state=State.APPLYING,
            requested_at=self._clock(),
        )
        try:
            if not self.simulate:
                containment = containment.update(container_id=self._mechanism.locate(order.ip))
                # Se registra antes de actuar: si el proceso se interrumpe, la revisión
                # encuentra el equipo y resuelve su estado.
                self._registry.save(containment)
                self._mechanism.isolate(containment.container_id, order.ip)
        except MechanismError as error:
            log.error("No se pudo aislar %s: %s", order.ip, error)
            return self._registry.save(self._failed(containment, str(error)))
        log.info("Aislado %s durante %s min", order.ip, order.ttl_min)
        return self._registry.save(self._isolated(containment))

    def _review(self, containment: Containment) -> None:
        if not containment.simulated and not self._mechanism.is_isolated(containment.container_id):
            if containment.state is State.APPLYING:
                self._registry.save(self._failed(containment, "El aislamiento se interrumpió"))
                return
            log.warning("%s volvió a la red sin intervención del servicio", containment.ip)
            self._registry.save(containment.update(state=State.LOST, closed_at=self._clock()))
            return
        if containment.state is State.APPLYING:
            containment = self._registry.save(self._isolated(containment))
        if containment.expires_at is not None and containment.expires_at <= self._clock():
            self._release(containment, State.EXPIRED)

    def _release(self, containment: Containment, state: State) -> Containment:
        if not containment.simulated:
            try:
                self._mechanism.release(containment.container_id, containment.ip)
            except MechanismError as error:
                self._registry.save(containment.update(error=str(error)))
                raise
        log.info("Liberado %s (%s)", containment.ip, state)
        return self._registry.save(
            containment.update(state=state, closed_at=self._clock(), error=None)
        )

    def _isolated(self, containment: Containment) -> Containment:
        now = self._clock()
        return containment.update(
            state=State.ISOLATED,
            isolated_at=now,
            expires_at=now + timedelta(minutes=containment.ttl_min),
        )

    def _failed(self, containment: Containment, reason: str) -> Containment:
        return containment.update(state=State.FAILED, closed_at=self._clock(), error=reason)

    def _find(self, containment_id: str) -> Containment:
        containment = self._registry.get(containment_id)
        if containment is None:
            raise UnknownContainment(containment_id)
        return containment
