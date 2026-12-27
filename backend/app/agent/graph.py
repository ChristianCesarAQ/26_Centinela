"""Grafo LangGraph que conduce una alerta hasta la decisión de política.

    recibir_alerta ──(inválida / sin inventario)──────────────┐
          │                                                   │
    consultar_rag        (si falla, sigue sin contexto)       │
          │                                                   │
       analizar ──(el modelo falla o responde mal)────────────┤
          │                                                   │
    generar_propuesta                                         │
          │                                                   │
    evaluar_politica                                          │
          │                                                   │
    registrar_resultado ◄─────────────────────────────────────┘

El grafo no ejecuta acciones: termina en la decisión del motor de políticas. La
propia topología impone la salvaguarda, porque la única salida de generar_propuesta
es evaluar_politica. Todos los caminos concluyen en registrar_resultado, de modo que
los análisis fallidos también dejan constancia.
"""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

from langgraph.graph import END, START, StateGraph

from app.policy import PolicyConfig

from .config import AgentConfig
from .models import AnalysisRecord
from .nodes import AlertNodes
from .ports import AgentDependencies
from .state import AgentState

RECEIVE = "recibir_alerta"
RETRIEVE = "consultar_rag"
ANALYZE = "analizar"
GENERATE = "generar_propuesta"
EVALUATE = "evaluar_politica"
RECORD = "registrar_resultado"


def build_graph(nodes: AlertNodes):
    graph = StateGraph(AgentState)
    graph.add_node(RECEIVE, nodes.receive_alert)
    graph.add_node(RETRIEVE, nodes.retrieve_context)
    graph.add_node(ANALYZE, nodes.analyze)
    graph.add_node(GENERATE, nodes.generate_proposal)
    graph.add_node(EVALUATE, nodes.evaluate_policy)
    graph.add_node(RECORD, nodes.record_result)

    graph.add_edge(START, RECEIVE)
    graph.add_conditional_edges(RECEIVE, _continue_to(RETRIEVE), [RETRIEVE, RECORD])
    graph.add_edge(RETRIEVE, ANALYZE)
    graph.add_conditional_edges(ANALYZE, _continue_to(GENERATE), [GENERATE, RECORD])
    graph.add_edge(GENERATE, EVALUATE)
    graph.add_edge(EVALUATE, RECORD)
    graph.add_edge(RECORD, END)
    return graph.compile()


def _continue_to(next_node: str) -> Callable[[AgentState], str]:
    """Desvía al registro final en cuanto un nodo fija un estado terminal."""

    def route(state: AgentState) -> str:
        return RECORD if state.get("status") is not None else next_node

    return route


class AlertAgent:
    """Fachada del grafo: analiza una alerta y devuelve el resultado registrado."""

    def __init__(self, deps: AgentDependencies, config: AgentConfig | None = None) -> None:
        self.deps = deps
        self.config = config or AgentConfig()
        _check_degraded_cap(deps, self.config)
        self.graph = build_graph(AlertNodes(deps, self.config))

    def analyze(self, raw_alert: object) -> AnalysisRecord:
        state = self.graph.invoke(
            {
                "analysis_id": uuid4(),
                "started_at": self.deps.clock(),
                "raw_alert": raw_alert,
                "errors": [],
            }
        )
        return state["record"]


def _check_degraded_cap(deps: AgentDependencies, config: AgentConfig) -> None:
    # Reducir high_confidence_min sin ajustar este tope permitiría aislar de forma
    # autónoma un host analizado sin contexto. Se detecta al construir el agente, antes
    # de procesar la primera alerta.
    policy_config = getattr(deps.policy, "config", None)
    if (
        isinstance(policy_config, PolicyConfig)
        and config.degraded_confidence_cap >= policy_config.high_confidence_min
    ):
        raise ValueError(
            "degraded_confidence_cap debe ser menor que high_confidence_min del "
            "Policy Engine; usa AgentConfig.for_policy(...)"
        )
