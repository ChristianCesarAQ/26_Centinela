"""API operativa: consulta de incidentes, revisión humana y control de contenciones.

Todas las rutas requieren una sesión activa. Las que autorizan, rechazan o modifican
una contención exigen además el rol de administrador y un token CSRF válido.
"""

from __future__ import annotations

import logging
from datetime import UTC
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import and_, case, desc, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.alerts.models import FlowFeatures
from app.alerts.service import retry_analysis
from app.auth.dependencies import (
    AuthUser,
    require_admin_csrf,
    require_csrf,
    require_user,
)
from app.containment import (
    ActionAuthorizationError,
    ContainmentClient,
    ContainmentError,
    ContainmentGateway,
    contain,
    gateway_from_env,
    is_simulated,
    keep_action,
    release_action,
)
from app.db.database import get_engine
from app.db.models import (
    Action,
    AgentAnalysis,
    Alert,
    AlertFeatures,
    AlertRead,
    AlertStatusHistory,
    AuditEvent,
    DecisionReview,
    Host,
    PolicyDecision,
)
from app.db.repository import (
    InvalidAlertTransition,
    UnknownAlertError,
    is_blocked,
    is_contained,
    transition_alert,
)

from .schemas import (
    ActionItem,
    ActionStatus,
    AlertDetail,
    AlertItem,
    AlertStatus,
    AlertStatusResponse,
    AuditItem,
    ContainmentMode,
    DecisionItem,
    HostDetail,
    HostItem,
    PageResponse,
    ReviewRequest,
    ReviewResponse,
)

router = APIRouter(dependencies=[Depends(require_user)])
log = logging.getLogger(__name__)


# Alertas que todavía requieren atención o mantienen un equipo aislado.
OPEN_STATUSES = ("pending_approval", "escalated", "approved", "contained")


def get_session():
    with Session(get_engine()) as session:
        yield session


def get_gateway() -> ContainmentGateway:
    try:
        return gateway_from_env()
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=503, detail="Falta la clave de firma") from error


def get_client(gateway: ContainmentGateway = Depends(get_gateway)) -> ContainmentClient:
    return gateway.client


def _page(page: int, page_size: int, total: int, items: list) -> PageResponse:
    return PageResponse(items=items, page=page, page_size=page_size, total=total)


def _involves(host: Host):
    """Condición que selecciona las alertas en las que el host es origen o destino."""
    return or_(Alert.host_id == host.host_id, Alert.source_ip == host.ip_address)


def _decision(session: Session, alert_id: UUID) -> DecisionItem | None:
    value = session.scalar(
        select(PolicyDecision)
        .where(PolicyDecision.alert_id == alert_id)
        .order_by(desc(PolicyDecision.decision_id))
    )
    if value is None:
        return None
    action_host = session.get(Host, value.target_host_id) if value.target_host_id else None
    return DecisionItem(
        decision_id=value.decision_id,
        decision_type=value.decision_type,
        confidence=value.confidence,
        proposed_action=value.proposed_action,
        ttl_min=value.ttl_min,
        reason=value.reason,
        evaluated_at=value.evaluated_at,
        action_host_id=value.target_host_id,
        action_host_name=action_host.hostname if action_host else None,
    )


def _alert_item(
    session: Session,
    alert: Alert,
    *,
    is_read: bool = False,
) -> AlertItem:
    source_ip = str(alert.source_ip) if alert.source_ip else None
    target = session.get(Host, alert.host_id)
    source_hostname = (
        session.scalar(select(Host.hostname).where(Host.ip_address == source_ip))
        if source_ip
        else None
    )
    return AlertItem(
        alert_id=alert.alert_id,
        sensor_id=alert.sensor_id,
        host_id=alert.host_id,
        source_ip=source_ip,
        source_hostname=source_hostname,
        target_ip=str(target.ip_address),
        target_hostname=target.hostname,
        origin_kind=alert.origin_kind,
        priority=alert.priority,
        anomaly_score=alert.anomaly_score,
        status=alert.status,
        observed_at=alert.observed_at,
        received_at=alert.received_at,
        is_read=is_read,
        decision=_decision(session, alert.alert_id),
    )


def _action_item(session: Session, action: Action) -> ActionItem:
    decision = session.get(PolicyDecision, action.decision_id)
    ttl = decision.ttl_min if decision else None
    expires = (
        action.expires_at.astimezone(UTC)
        if action.expires_at and action.expires_at.tzinfo
        else action.expires_at.replace(tzinfo=UTC)
        if action.expires_at
        else None
    )
    return ActionItem(
        action_id=action.action_id,
        decision_id=action.decision_id,
        alert_id=decision.alert_id if decision else UUID(int=0),
        host_id=decision.target_host_id if decision else None,
        action_type=action.action_type,
        status=action.status,
        requested_at=action.requested_at,
        executed_at=action.executed_at,
        released_at=action.released_at,
        ttl_min=ttl,
        expires_at=expires,
        result=action.result,
        simulated=is_simulated(action),
    )


def _host_state(host: Host, containments: list[Action]) -> dict:
    """Estado del host y, si está en cuarentena, si el aislamiento es simulado."""
    if host.is_protected:
        return {"status": "protected"}
    if not containments:
        return {"status": "normal"}
    return {
        "status": "quarantine",
        "containment_simulated": all(is_simulated(action) for action in containments),
    }


def _audit_item(event: AuditEvent) -> AuditItem:
    return AuditItem(
        audit_id=event.audit_id,
        user_id=event.user_id,
        event_type=event.event_type,
        entity_type=event.entity_type,
        entity_id=event.entity_id,
        occurred_at=event.occurred_at,
    )


@router.get("/hosts", response_model=PageResponse)
def list_hosts(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
):
    # Las alertas también crean filas para direcciones ajenas al inventario, incluidas las de
    # Internet; se consultan desde la propia alerta.
    total = (
        session.scalar(select(func.count()).select_from(Host).where(Host.is_registered.is_(True)))
        or 0
    )
    hosts = session.scalars(
        select(Host)
        .where(Host.is_registered.is_(True))
        .order_by(Host.host_id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = []
    for host in hosts:
        active = (
            session.scalar(
                select(func.count())
                .select_from(Alert)
                .where(_involves(host), Alert.status.in_(OPEN_STATUSES))
            )
            or 0
        )
        containments = session.scalars(
            select(Action)
            .join(PolicyDecision, PolicyDecision.decision_id == Action.decision_id)
            .where(
                PolicyDecision.target_host_id == host.host_id,
                Action.status == "executed",
            )
        ).all()
        items.append(
            HostItem(
                host_id=host.host_id,
                ip_address=str(host.ip_address),
                hostname=host.hostname,
                is_protected=host.is_protected,
                is_registered=host.is_registered,
                active_alerts=active,
                last_seen=host.last_seen,
                **_host_state(host, containments),
            )
        )
    return _page(page, page_size, total, items)


@router.get("/hosts/{host_id}", response_model=HostDetail)
def get_host(host_id: int, session: Session = Depends(get_session)):
    host = session.get(Host, host_id)
    if host is None:
        raise HTTPException(status_code=404, detail="Host no encontrado")
    alerts = session.scalars(
        select(Alert).where(_involves(host)).order_by(desc(Alert.observed_at)).limit(100)
    ).all()
    actions = session.scalars(
        select(Action)
        .join(PolicyDecision, PolicyDecision.decision_id == Action.decision_id)
        .where(PolicyDecision.target_host_id == host_id)
        .order_by(desc(Action.requested_at))
        .limit(100)
    ).all()
    containments = [action for action in actions if action.status == "executed"]
    return HostDetail(
        host_id=host.host_id,
        ip_address=str(host.ip_address),
        hostname=host.hostname,
        is_protected=host.is_protected,
        is_registered=host.is_registered,
        active_alerts=sum(alert.status in OPEN_STATUSES for alert in alerts),
        last_seen=host.last_seen,
        **_host_state(host, containments),
        alerts=[_alert_item(session, alert) for alert in alerts],
        actions=[_action_item(session, action) for action in actions],
    )


@router.get("/alerts/unread-count")
def unread_alert_count(
    user: AuthUser = Depends(require_user),
    session: Session = Depends(get_session),
):
    count = session.scalar(
        select(func.count(Alert.alert_id))
        .outerjoin(
            AlertRead,
            and_(
                AlertRead.alert_id == Alert.alert_id,
                AlertRead.user_id == user.user_id,
            ),
        )
        .where(AlertRead.alert_id.is_(None), Alert.source_ip.is_not(None))
    )
    return {"count": count or 0}


@router.get("/alerts", response_model=PageResponse)
def list_alerts(
    status: AlertStatus | None = None,
    host_id: int | None = Query(None, gt=0),
    sensor_id: int | None = Query(None, gt=0),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: AuthUser = Depends(require_user),
    session: Session = Depends(get_session),
):
    filters = []
    if status is not None:
        filters.append(Alert.status == status.value)
    if host_id:
        filters.append(Alert.host_id == host_id)
    if sensor_id:
        filters.append(Alert.sensor_id == sensor_id)
    # Sin origen no se distingue al emisor del equipo afectado, un dato que el panel
    # necesita. Solo ocurre en registros previos a la columna source_ip.
    filters.append(Alert.source_ip.is_not(None))
    condition = and_(*filters)
    total = session.scalar(select(func.count()).select_from(Alert).where(condition)) or 0
    # Las alertas críticas sin atender encabezan la lista: nada las mitiga mientras tanto.
    unattended = and_(Alert.status == "escalated", Alert.priority == "critical")
    alerts = session.scalars(
        select(Alert)
        .where(condition)
        .order_by(case((unattended, 0), else_=1), desc(Alert.observed_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    read_ids = set()
    if alerts:
        read_ids = set(
            session.scalars(
                select(AlertRead.alert_id).where(
                    AlertRead.user_id == user.user_id,
                    AlertRead.alert_id.in_([alert.alert_id for alert in alerts]),
                )
            )
        )
    return _page(
        page,
        page_size,
        total,
        [_alert_item(session, alert, is_read=alert.alert_id in read_ids) for alert in alerts],
    )


@router.post("/alerts/{alert_id}/read", status_code=204)
def mark_alert_read(
    alert_id: UUID,
    user: AuthUser = Depends(require_csrf),
    session: Session = Depends(get_session),
):
    with session.begin():
        if session.get(Alert, alert_id) is None:
            raise HTTPException(status_code=404, detail="Alerta no encontrada")
        session.execute(
            pg_insert(AlertRead)
            .values(user_id=user.user_id, alert_id=alert_id)
            .on_conflict_do_nothing(index_elements=["user_id", "alert_id"])
        )
    return Response(status_code=204)


@router.get("/alerts/{alert_id}", response_model=AlertDetail)
def get_alert(
    alert_id: UUID,
    user: AuthUser = Depends(require_user),
    session: Session = Depends(get_session),
):
    alert = session.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alerta no encontrada")
    features = session.get(AlertFeatures, alert_id)
    analyses = session.scalars(
        select(AgentAnalysis)
        .where(AgentAnalysis.alert_id == alert_id)
        .order_by(desc(AgentAnalysis.finished_at))
    ).all()
    reviews = session.scalars(
        select(DecisionReview)
        .join(PolicyDecision, PolicyDecision.decision_id == DecisionReview.decision_id)
        .where(PolicyDecision.alert_id == alert_id)
        .order_by(desc(DecisionReview.reviewed_at))
    ).all()
    actions = session.scalars(
        select(Action)
        .join(PolicyDecision, PolicyDecision.decision_id == Action.decision_id)
        .where(PolicyDecision.alert_id == alert_id)
        .order_by(desc(Action.requested_at))
    ).all()
    history = session.scalars(
        select(AlertStatusHistory)
        .where(AlertStatusHistory.alert_id == alert_id)
        .order_by(desc(AlertStatusHistory.changed_at))
    ).all()
    audit = session.scalars(
        select(AuditEvent)
        .where(AuditEvent.entity_id == str(alert_id))
        .order_by(desc(AuditEvent.occurred_at))
    ).all()
    item = _alert_item(
        session,
        alert,
        is_read=session.get(AlertRead, (user.user_id, alert.alert_id)) is not None,
    )
    feature_values = (
        {
            name: value
            for name in FlowFeatures.model_fields
            if (value := getattr(features, name)) is not None
        }
        if features
        else {}
    )
    return AlertDetail(
        **item.model_dump(),
        features=feature_values,
        usual_max=features.usual_max if features else None,
        analyses=[
            {
                "analysis_id": value.analysis_id,
                "status": value.status,
                "rag_available": value.rag_available,
                "context_doc_ids": value.context_doc_ids,
                "action": value.action,
                "confidence": value.confidence,
                "rationale": value.rationale,
                "errors": value.errors,
                "finished_at": value.finished_at,
            }
            for value in analyses
        ],
        reviews=[
            {
                "review_id": value.review_id,
                "decision_id": value.decision_id,
                "reviewed_by": value.reviewed_by,
                "outcome": value.outcome,
                "comment": value.comment,
                "reviewed_at": value.reviewed_at,
            }
            for value in reviews
        ],
        actions=[_action_item(session, action) for action in actions],
        history=[
            {
                "old_status": value.old_status,
                "new_status": value.new_status,
                "reason": value.reason,
                "changed_at": value.changed_at,
            }
            for value in history
        ],
        audit_events=[_audit_item(value) for value in audit],
    )


@router.post("/alerts/{alert_id}/approve", response_model=ReviewResponse)
def approve_alert(
    alert_id: UUID,
    body: ReviewRequest,
    user: AuthUser = Depends(require_admin_csrf),
    session: Session = Depends(get_session),
    gateway: ContainmentGateway = Depends(get_gateway),
):
    try:
        # La revisión se confirma en su propia transacción, antes de la contención: si
        # esta falla, se conserva quién aprobó, cuándo y con qué comentario.
        with session.begin():
            alert = session.scalar(
                select(Alert).where(Alert.alert_id == alert_id).with_for_update()
            )
            if alert is None:
                raise HTTPException(status_code=404, detail="Alerta no encontrada")
            decision = _latest_decision(session, alert_id)
            if decision is None or decision.decision_type != "approval_required":
                raise HTTPException(status_code=409, detail="La alerta no requiere aprobación")
            if alert.status != "pending_approval":
                raise HTTPException(status_code=409, detail="La alerta ya fue procesada")
            if decision.target_host_id and is_contained(session, decision.target_host_id):
                raise HTTPException(status_code=409, detail="El origen ya está aislado")
            if decision.proposed_action == "block_ip" and is_blocked(session, str(alert.source_ip)):
                raise HTTPException(status_code=409, detail="El origen ya está bloqueado")
            session.add(
                DecisionReview(
                    decision_id=decision.decision_id,
                    reviewed_by=user.user_id,
                    outcome="approved",
                    comment=body.comment,
                )
            )
            session.add(
                AuditEvent(
                    user_id=user.user_id,
                    event_type="decision_approved",
                    entity_type="alert",
                    entity_id=str(alert_id),
                )
            )
            transition_alert(session, alert_id, "approved", body.comment, user.user_id)
            decision_id = decision.decision_id
        return _contain(session, alert_id, decision_id, gateway)
    except InvalidAlertTransition as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/alerts/{alert_id}/contain", response_model=ReviewResponse)
def retry_containment(
    alert_id: UUID,
    user: AuthUser = Depends(require_admin_csrf),
    session: Session = Depends(get_session),
    gateway: ContainmentGateway = Depends(get_gateway),
):
    """Repite una contención autorizada que no llegó a completarse."""
    with session.begin():
        alert = session.scalar(select(Alert).where(Alert.alert_id == alert_id).with_for_update())
        if alert is None:
            raise HTTPException(status_code=404, detail="Alerta no encontrada")
        decision = _latest_decision(session, alert_id)
        if decision is None or alert.status != "approved":
            raise HTTPException(
                status_code=409, detail="La alerta no tiene una contención pendiente"
            )
        session.add(
            AuditEvent(
                user_id=user.user_id,
                event_type="containment_retried",
                entity_type="alert",
                entity_id=str(alert_id),
            )
        )
        decision_id = decision.decision_id
    return _contain(session, alert_id, decision_id, gateway)


def _latest_decision(session: Session, alert_id: UUID) -> PolicyDecision | None:
    return session.scalar(
        select(PolicyDecision)
        .where(PolicyDecision.alert_id == alert_id)
        .order_by(desc(PolicyDecision.decision_id))
        .limit(1)
        .with_for_update()
    )


def _contain(
    session: Session, alert_id: UUID, decision_id: int, gateway: ContainmentGateway
) -> ReviewResponse:
    try:
        action_id, status = contain(session, decision_id, gateway, allow_reviewed=True)
    except ActionAuthorizationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if status == "pending":
        raise HTTPException(
            status_code=503,
            detail="La contención no se ha confirmado; su estado se actualizará en un minuto",
        )
    if status != "executed":
        raise HTTPException(status_code=503, detail="La contención falló")
    return ReviewResponse(
        alert_id=alert_id,
        decision_id=decision_id,
        action_id=action_id,
        alert_status="contained",
        action_status=status,
    )


@router.post("/alerts/{alert_id}/reject", response_model=ReviewResponse)
def reject_alert(
    alert_id: UUID,
    body: ReviewRequest,
    user: AuthUser = Depends(require_admin_csrf),
    session: Session = Depends(get_session),
):
    with session.begin():
        alert = session.scalar(select(Alert).where(Alert.alert_id == alert_id).with_for_update())
        if alert is None:
            raise HTTPException(status_code=404, detail="Alerta no encontrada")
        decision = _latest_decision(session, alert_id)
        # Una alerta aprobada también puede descartarse mientras su contención no se complete.
        if decision is None or alert.status not in ("pending_approval", "approved"):
            raise HTTPException(status_code=409, detail="La alerta no requiere aprobación")
        if session.scalar(
            select(Action.action_id)
            .where(Action.decision_id == decision.decision_id, Action.status == "pending")
            .limit(1)
        ):
            raise HTTPException(
                status_code=409, detail="La contención está en curso; espera a que se confirme"
            )
        session.add(
            DecisionReview(
                decision_id=decision.decision_id,
                reviewed_by=user.user_id,
                outcome="denied",
                comment=body.comment,
            )
        )
        session.add(
            AuditEvent(
                user_id=user.user_id,
                event_type="decision_rejected",
                entity_type="alert",
                entity_id=str(alert_id),
            )
        )
        transition_alert(session, alert_id, "rejected", body.comment, user.user_id)
    return ReviewResponse(
        alert_id=alert_id,
        decision_id=decision.decision_id,
        action_id=None,
        alert_status="rejected",
        action_status=None,
    )


@router.post("/alerts/{alert_id}/resolve", response_model=AlertStatusResponse)
def resolve_alert(
    alert_id: UUID,
    body: ReviewRequest,
    user: AuthUser = Depends(require_admin_csrf),
    session: Session = Depends(get_session),
):
    """Cierra una alerta escalada, una vez atendida fuera de Centinela."""
    try:
        with session.begin():
            status = transition_alert(session, alert_id, "resolved", body.comment, user.user_id)
            session.add(
                AuditEvent(
                    user_id=user.user_id,
                    event_type="alert_resolved",
                    entity_type="alert",
                    entity_id=str(alert_id),
                )
            )
    except UnknownAlertError as error:
        raise HTTPException(status_code=404, detail="Alerta no encontrada") from error
    except InvalidAlertTransition as error:
        raise HTTPException(
            status_code=409, detail="La alerta no está pendiente de intervención"
        ) from error
    return AlertStatusResponse(alert_id=alert_id, alert_status=status)


@router.post("/alerts/{alert_id}/retry", status_code=202, response_model=AlertStatusResponse)
def retry_alert_analysis(
    alert_id: UUID,
    user: AuthUser = Depends(require_admin_csrf),
    session: Session = Depends(get_session),
):
    """Devuelve a la cola una alerta cuyo análisis agotó los intentos automáticos."""
    try:
        with session.begin():
            reception = retry_analysis(session, alert_id, user.user_id)
    except UnknownAlertError as error:
        raise HTTPException(status_code=404, detail="Alerta no encontrada") from error
    except InvalidAlertTransition as error:
        raise HTTPException(
            status_code=409, detail="La alerta no tiene un análisis fallido"
        ) from error
    return AlertStatusResponse(alert_id=reception.alert_id, alert_status=reception.status)


@router.get("/containment", response_model=ContainmentMode)
def containment_mode(client: ContainmentClient = Depends(get_client)):
    """Informa de si las próximas contenciones cambiarán la red o solo se simularán."""
    try:
        return ContainmentMode(simulated=client.is_simulated())
    except ContainmentError as error:
        raise HTTPException(
            status_code=503, detail="El servicio de contención no responde"
        ) from error


@router.get("/actions", response_model=PageResponse)
def list_actions(
    status: ActionStatus | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
):
    condition = Action.status == status.value if status is not None else True
    total = session.scalar(select(func.count()).select_from(Action).where(condition)) or 0
    actions = session.scalars(
        select(Action)
        .where(condition)
        .order_by(desc(Action.requested_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return _page(page, page_size, total, [_action_item(session, action) for action in actions])


@router.get("/actions/{action_id}", response_model=ActionItem)
def get_action(action_id: int, session: Session = Depends(get_session)):
    action = session.get(Action, action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="Acción no encontrada")
    return _action_item(session, action)


@router.post(
    "/actions/{action_id}/keep",
    response_model=ActionItem,
)
def keep_containment(
    action_id: int = Path(gt=0),
    user: AuthUser = Depends(require_admin_csrf),
    session: Session = Depends(get_session),
    gateway: ContainmentGateway = Depends(get_gateway),
):
    try:
        action = keep_action(session, action_id, gateway, user.user_id)
    except ActionAuthorizationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ContainmentError as error:
        log.error("No se pudo mantener la acción %s: %s", action_id, error)
        raise HTTPException(
            status_code=503, detail="No se pudo mantener la contención; puede reintentarse"
        ) from error
    if action is None:
        raise HTTPException(status_code=404, detail="Acción no encontrada")
    return _action_item(session, action)


@router.post(
    "/actions/{action_id}/release",
    response_model=ActionItem,
)
def release_containment(
    action_id: int = Path(gt=0),
    user: AuthUser = Depends(require_admin_csrf),
    session: Session = Depends(get_session),
    gateway: ContainmentGateway = Depends(get_gateway),
):
    try:
        action = release_action(session, action_id, gateway, user.user_id)
    except ActionAuthorizationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ContainmentError as error:
        log.error("No se pudo liberar la acción %s: %s", action_id, error)
        raise HTTPException(
            status_code=503, detail="No se pudo liberar el host; puede reintentarse"
        ) from error
    if action is None:
        raise HTTPException(status_code=404, detail="Acción no encontrada")
    return _action_item(session, action)


@router.get("/audit-events", response_model=PageResponse)
def list_audit_events(
    event_type: str | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
):
    filters = [
        value
        for value in (
            AuditEvent.event_type == event_type if event_type else None,
            AuditEvent.entity_type == entity_type if entity_type else None,
            AuditEvent.entity_id == entity_id if entity_id else None,
        )
        if value is not None
    ]
    condition = and_(*filters) if filters else True
    total = session.scalar(select(func.count()).select_from(AuditEvent).where(condition)) or 0
    events = session.scalars(
        select(AuditEvent)
        .where(condition)
        .order_by(desc(AuditEvent.occurred_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return _page(page, page_size, total, [_audit_item(event) for event in events])
