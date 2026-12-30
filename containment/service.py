"""Ejecución de las órdenes verificadas y ciclo de vida de las contenciones."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta

from inventory import Limits
from mechanism import Mechanism, MechanismError
from orders import KeepOrder, Order, ReleaseOrder, StartOrder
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

    ``mechanisms`` asocia cada tipo de orden, ``isolate`` o ``block``, con quien la ejecuta.
    """

    def __init__(
        self,
        registry: Registry,
        mechanisms: Mapping[str, Mechanism],
        limits: Limits,
        *,
        simulate: bool,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._registry = registry
        self._mechanisms = mechanisms
        self._limits = limits
        self._clock = clock
        # Las órdenes y la revisión periódica no pueden actuar a la vez sobre un equipo.
        self._lock = threading.Lock()
        self.simulate = simulate

    def get(self, containment_id: str) -> Containment:
        with self._lock:
            return self._find(containment_id)

    def apply(self, order: Order) -> Containment:
        with self._lock:
            if not isinstance(order, (KeepOrder, ReleaseOrder)):
                return self._start(order)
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

    def _start(self, order: StartOrder) -> Containment:
        existing = self._registry.get(order.containment)
        if existing is not None:
            if (existing.kind, existing.ip) != (order.op, order.ip):
                raise OrderRejected("El identificador pertenece a otra contención")
            return existing
        if order.op == "isolate" and not self._limits.can_isolate(order.ip):
            raise OrderRejected("El equipo está protegido o no está registrado")
        if order.op == "block" and not self._limits.can_block(order.ip):
            raise OrderRejected("La dirección pertenece a la red propia y no puede bloquearse")
        if any(active.ip == order.ip for active in self._registry.active()):
            raise OrderRejected("La dirección ya tiene una contención activa")

        containment = Containment(
            id=order.containment,
            kind=order.op,
            ip=order.ip,
            ttl_min=order.ttl_min,
            simulated=self.simulate,
            state=State.APPLYING,
            requested_at=self._clock(),
        )
        try:
            if not self.simulate:
                mechanism = self._mechanisms[order.op]
                containment = containment.update(container_id=mechanism.locate(order.ip))
                # Se registra antes de actuar: si el proceso se interrumpe, la revisión
                # encuentra el equipo y resuelve su estado.
                self._registry.save(containment)
                mechanism.isolate(containment.container_id, order.ip)
        except MechanismError as error:
            log.error("No se pudo contener %s (%s): %s", order.ip, order.op, error)
            return self._registry.save(self._failed(containment, str(error)))
        log.info("Contenido %s (%s) durante %s min", order.ip, order.op, order.ttl_min)
        return self._registry.save(self._isolated(containment))

    def _review(self, containment: Containment) -> None:
        mechanism = self._mechanisms[containment.kind]
        if not containment.simulated and not mechanism.is_isolated(containment.container_id):
            if containment.state is State.APPLYING:
                self._registry.save(self._failed(containment, "El aislamiento se interrumpió"))
                return
            log.warning("La contención de %s terminó por causas ajenas al servicio", containment.ip)
            self._registry.save(containment.update(state=State.LOST, closed_at=self._clock()))
            return
        if containment.state is State.APPLYING:
            containment = self._registry.save(self._isolated(containment))
        if containment.expires_at is not None and containment.expires_at <= self._clock():
            self._release(containment, State.EXPIRED)

    def _release(self, containment: Containment, state: State) -> Containment:
        if not containment.simulated:
            try:
                self._mechanisms[containment.kind].release(containment.container_id, containment.ip)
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
