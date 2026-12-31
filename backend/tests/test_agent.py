"""Pruebas del orquestador con RAG, modelo e inventario simulados.

El motor de políticas es el real, con un reloj fijo, para comprobar la decisión final y no
solo el recorrido del grafo. No requieren red, credenciales ni Docker.
"""

import ast
import json
import logging
import os
import subprocess
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from app.agent import (
    AgentConfig,
    AgentDependencies,
    AlertAgent,
    AnalysisStatus,
    ContextDocument,
    HostInfo,
    PreviousAlert,
    RetrievedContext,
)
from app.agent.adapters import (
    InMemoryAnalysisRecorder,
    KnowledgeBaseRetriever,
    OpenAIChatModel,
    StaticHostInventory,
)
from app.agent.graph import EVALUATE, GENERATE
from app.alerts import AnomalyAlert, HostKind
from app.policy import DecisionType, PolicyConfig, PolicyEngine

NOW = datetime(2026, 11, 2, 17, 0, 30, tzinfo=UTC)
BACKEND_DIR = Path(__file__).resolve().parents[1]
AGENT_DIR = BACKEND_DIR / "app" / "agent"

INCIDENT = ContextDocument(
    doc_id="Incidente_001",
    title="INCIDENTE Incidente_001",
    kind="incidente",
    rank=1,
    semantic_similarity=0.83,
    text="Un escaneo contactó 152 puertos distintos de client-b con paquetes "
    "SYN sin respuesta. Se aisló attacker en vlan-quarantine "
    "durante 30 minutos.",
)
POLICY = ContextDocument(
    doc_id="politica_contencion",
    title="POLÍTICA DE CONTENCIÓN DE HOSTS - Centinela-IA",
    kind="politica",
    rank=2,
    semantic_similarity=0.55,
    text="Score alto: se puede aislar de forma autónoma si el host no está protegido.",
)
HOSTS = {
    "172.19.0.6": "attacker",
    "172.19.0.7": "client-b",
    "172.19.0.2": "backend",
}
_DEFAULT = object()


def setUpModule():
    logging.getLogger("app").setLevel(logging.CRITICAL)  # los errores simulados son intencionados


def alert_payload(**overrides):
    values = {
        "sensor_id": "sensor-lab",
        "source_ip": "172.19.0.6",
        "target_ip": "172.19.0.7",
        "observed_at": datetime(2026, 11, 2, 17, 0, 5, tzinfo=UTC),
        "window_start": datetime(2026, 11, 2, 17, 0, tzinfo=UTC),
        "window_end": datetime(2026, 11, 2, 17, 0, 10, tzinfo=UTC),
        "features": {
            "dst_ports_distinct": 121,
            "dst_ips_distinct": 1,
            "syn_count": 121,
            "syn_ack_ratio": 121.0,
            "pkt_count": 121,
            "mean_pkt_size": 58.0,
        },
        "anomaly_score": 0.709,
    }
    values.update(overrides)
    return values


def valid_alert(**overrides):
    return AnomalyAlert(**alert_payload(**overrides))


def model_answer(**overrides):
    values = {
        "action": "quarantine_host",
        "confidence": 0.9,
        "ttl_min": None,
        "rationale": "Escaneo de puertos equivalente a Incidente_001.",
        "precedent_ids": ["Incidente_001"],
    }
    values.update(overrides)
    return json.dumps(values)


class FakeRetriever:
    def __init__(self, documents=(INCIDENT, POLICY), error=None, result=_DEFAULT):
        self.documents = tuple(documents)
        self.error = error
        self.result = result
        self.queries = []

    def retrieve(self, query):
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        if self.result is not _DEFAULT:
            return self.result
        return RetrievedContext(
            query=query, relevant=bool(self.documents), documents=self.documents
        )


class FakeModel:
    def __init__(self, answer=_DEFAULT, error=None):
        self.answer = model_answer() if answer is _DEFAULT else answer
        self.error = error
        self.prompts = []

    def complete(self, system_prompt, user_prompt):
        self.prompts.append((system_prompt, user_prompt))
        if self.error is not None:
            raise self.error
        return self.answer


class SpyPolicy:
    """Motor de políticas real que conserva las propuestas recibidas."""

    def __init__(self, engine=None, error=None):
        self.engine = engine or PolicyEngine(clock=lambda: NOW)
        self.config = self.engine.config
        self.error = error
        self.proposals = []

    def evaluate(self, proposal):
        self.proposals.append(proposal)
        if self.error is not None:
            raise self.error
        return self.engine.evaluate(proposal)


class FakeInventory:
    def __init__(self, result=None, error=None, results=None):
        self.result = result
        self.error = error
        self.results = results

    def resolve(self, ip):
        if self.error is not None:
            raise self.error
        if self.results is not None:
            return self.results.get(ip)
        return self.result


class FailingRecorder:
    def record(self, record):
        raise ConnectionError("bitácora no disponible")


class AgentTestCase(unittest.TestCase):
    def make_agent(
        self,
        retriever=None,
        model=None,
        policy=None,
        inventory=None,
        recorder=None,
        config=None,
        history=None,
    ):
        self.retriever = retriever or FakeRetriever()
        self.model = model or FakeModel()
        self.policy = policy or SpyPolicy()
        self.inventory = inventory or StaticHostInventory(HOSTS)
        self.recorder = recorder or InMemoryAnalysisRecorder()
        deps = AgentDependencies(
            retriever=self.retriever,
            model=self.model,
            policy=self.policy,
            inventory=self.inventory,
            recorder=self.recorder,
            clock=lambda: NOW,
            history=history,
        )
        return AlertAgent(deps, config)

    def run_alert(self, raw=_DEFAULT, **deps):
        return self.make_agent(**deps).analyze(valid_alert() if raw is _DEFAULT else raw)

    def assert_no_proposal(self, record):
        self.assertEqual(self.policy.proposals, [])
        self.assertIsNone(record.action)
        self.assertIsNone(record.decision_type)
        self.assertEqual(self.recorder.records, [record])


class FlowTests(AgentTestCase):
    def test_valid_alert_runs_whole_graph(self):
        record = self.run_alert()
        self.assertEqual(record.status, AnalysisStatus.COMPLETED)
        self.assertEqual(record.decision_type, DecisionType.AUTONOMOUS)
        self.assertEqual(len(self.retriever.queries), 1)
        self.assertEqual(len(self.model.prompts), 1)
        self.assertEqual(len(self.policy.proposals), 1)
        self.assertEqual(self.recorder.records, [record])
        self.assertEqual(record.errors, ())

    def test_rag_is_queried_with_alert_data(self):
        self.run_alert()
        query = self.retriever.queries[0]
        for expected in (
            "172.19.0.6",
            "172.19.0.7",
            "121 puertos distintos",
            "10 segundos",
            "121 paquetes SYN",
            "0.71 (alto)",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, query)

    def test_usual_values_do_not_influence_the_model(self):
        usual = {"dst_ports_distinct": 4, "dst_ips_distinct": 14, "failed_connections": 0}
        self.run_alert(alert_payload(usual_max=usual))
        self.assertNotIn("usual_max", self.model.prompts[0][1])

    def test_failed_connections_are_described_only_when_known(self):
        self.run_alert()
        self.assertNotIn("No logró establecer", self.retriever.queries[0])
        measured = alert_payload()
        measured["features"]["failed_connections"] = 119
        self.run_alert(measured)
        self.assertIn("No logró establecer 119 conexiones", self.retriever.queries[-1])

    def test_model_receives_the_previous_activity_of_the_origin(self):
        alert = valid_alert()
        previous = PreviousAlert(
            observed_at=alert.observed_at - timedelta(seconds=6),
            anomaly_score=0.64,
            dst_ports_distinct=4,
            dst_ips_distinct=1,
            failed_connections=4,
        )
        cases = (
            ({"return_value": (previous,)}, "Hace 6 s: 4 puertos, 1 equipos, 4 conexiones", 0),
            ({"return_value": ()}, "Sin alertas de este origen", 0),
            ({"side_effect": ConnectionError}, "No se pudo consultar", 1),
        )
        for behaviour, expected, errors in cases:
            with self.subTest(expected):
                record = self.run_alert(alert, history=mock.Mock(previous=mock.Mock(**behaviour)))
                self.assertIn(expected, self.model.prompts[0][1])
                self.assertEqual(record.status, AnalysisStatus.COMPLETED)
                self.assertEqual(len(record.errors), errors)

    def test_model_receives_alert_and_context(self):
        self.run_alert()
        system_prompt, user_prompt = self.model.prompts[0]
        self.assertIn('"quarantine_host"', system_prompt)
        self.assertIn("172.19.0.6", user_prompt)
        self.assertIn("attacker: equipo interno del inventario", user_prompt)
        self.assertIn("doc_id: Incidente_001", user_prompt)
        self.assertIn(INCIDENT.text, user_prompt)

    def test_proposal_takes_target_and_score_from_trusted_sources(self):
        self.run_alert()
        proposal = self.policy.proposals[0]
        self.assertEqual(proposal.action, "quarantine_host")
        self.assertEqual(proposal.host_id, "attacker")
        self.assertEqual(proposal.anomaly_score, 0.709)  # procede de la alerta, no del modelo
        self.assertEqual(proposal.confidence, 0.9)
        self.assertIs(proposal.reversible, True)
        self.assertIs(proposal.host_kind, HostKind.REGISTERED)

    def test_record_contains_analysis_result(self):
        record = self.run_alert()
        self.assertEqual(record.host_ip, "172.19.0.6")
        self.assertEqual(record.host_name, "attacker")
        self.assertTrue(record.rag_available)
        self.assertEqual(record.context_doc_ids, ("Incidente_001", "politica_contencion"))
        self.assertEqual(record.precedent_ids, ("Incidente_001",))
        self.assertIn("Incidente_001", record.rationale)
        self.assertEqual(record.decision_ttl_min, 30)
        self.assertEqual(record.autonomous_actions_in_window, 0)
        self.assertEqual(record.evaluated_at, NOW)
        self.assertEqual(record.started_at, NOW)
        self.assertEqual(record.finished_at, NOW)

    def test_record_links_action_to_the_origin(self):
        inventory = FakeInventory(
            results={
                "172.19.0.6": HostInfo(
                    ip="172.19.0.6", host_id=6, name="attacker", kind=HostKind.REGISTERED
                ),
                "172.19.0.7": HostInfo(
                    ip="172.19.0.7", host_id=7, name="client-b", kind=HostKind.REGISTERED
                ),
            }
        )
        record = self.run_alert(inventory=inventory)
        self.assertEqual(record.target_host_id, 6)

    def test_inventory_protection_reaches_policy_engine_and_record(self):
        inventory = StaticHostInventory(HOSTS, protected_hosts={"172.19.0.6"})
        record = self.run_alert(inventory=inventory)
        self.assertEqual(record.status, AnalysisStatus.COMPLETED)
        self.assertEqual(record.decision_type, DecisionType.ESCALATED)
        self.assertIs(self.policy.proposals[0].host_kind, HostKind.PROTECTED)

    def test_model_confidence_maps_to_policy_levels(self):
        for confidence, expected in (
            (0.7, DecisionType.APPROVAL_REQUIRED),
            (0.2, DecisionType.LOG_ONLY),
        ):
            with self.subTest(confidence=confidence):
                record = self.run_alert(model=FakeModel(model_answer(confidence=confidence)))
                self.assertEqual(record.status, AnalysisStatus.COMPLETED)
                self.assertEqual(record.decision_type, expected)

    def test_accepts_alert_as_json(self):
        record = self.run_alert(valid_alert().model_dump_json())
        self.assertEqual(record.status, AnalysisStatus.COMPLETED)

    def test_no_relevant_precedents_is_not_an_error(self):
        record = self.run_alert(
            retriever=FakeRetriever(documents=()),
            model=FakeModel(model_answer(precedent_ids=[])),
        )
        self.assertEqual(record.status, AnalysisStatus.COMPLETED)
        self.assertTrue(record.rag_available)
        self.assertIn("No se encontraron precedentes", self.model.prompts[0][1])


class InvalidModelResponseTests(AgentTestCase):
    def test_invalid_responses_never_reach_policy(self):
        cases = {
            "no es JSON": "Recomiendo aislar el host.",
            "vacía": "",
            "lista": "[]",
            "null": "null",
            "JSON con texto extra": model_answer() + " listo",
            "campo desconocido": model_answer(command="docker rm -f backend"),
            "elige el host": model_answer(host_id="172.19.0.9"),
            "elige el score": model_answer(anomaly_score=1.0),
            "acción desconocida": model_answer(action="delete_host"),
            "acción en mayúsculas": model_answer(action="QUARANTINE_HOST"),
            "confianza mayor que 1": model_answer(confidence=1.5),
            "confianza negativa": model_answer(confidence=-0.1),
            "confianza como texto": model_answer(confidence="0.9"),
            "confianza booleana": model_answer(confidence=True),
            "confianza NaN": model_answer(confidence=float("nan")),
            "falta la confianza": json.dumps({"action": "quarantine_host", "rationale": "x"}),
            "falta la justificación": json.dumps({"action": "quarantine_host", "confidence": 0.9}),
            "TTL como texto": model_answer(ttl_min="30"),
            "TTL cero": model_answer(ttl_min=0),
            "precedente inventado": model_answer(precedent_ids=["Incidente_999"]),
            "respuesta enorme": model_answer(rationale="x" * 9000),
            "no es texto": json.loads(model_answer()),
            "None": None,
        }
        for name, answer in cases.items():
            with self.subTest(case=name):
                record = self.run_alert(model=FakeModel(answer))
                self.assertEqual(record.status, AnalysisStatus.FAILED)
                self.assert_no_proposal(record)
                self.assertTrue(record.errors[-1].startswith("Respuesta inválida del modelo"))

    def test_model_error_fails_safely(self):
        record = self.run_alert(model=FakeModel(error=TimeoutError("sin respuesta")))
        self.assertEqual(record.status, AnalysisStatus.FAILED)
        self.assert_no_proposal(record)
        self.assertEqual(record.errors, ("El modelo no respondió (TimeoutError)",))

    def test_errors_do_not_leak_exception_messages(self):
        error = RuntimeError("Incorrect API key provided: sk-test-secreto")
        record = self.run_alert(model=FakeModel(error=error))
        self.assertNotIn("sk-test-secreto", record.model_dump_json())


class RagFailureTests(AgentTestCase):
    def test_rag_error_continues_and_caps_confidence(self):
        record = self.run_alert(
            retriever=FakeRetriever(error=ConnectionError("chroma caído")),
            model=FakeModel(model_answer(precedent_ids=[])),
        )
        self.assertEqual(record.status, AnalysisStatus.COMPLETED)
        self.assertFalse(record.rag_available)
        self.assertIn("El RAG no está disponible", self.model.prompts[0][1])
        self.assertEqual(record.model_confidence, 0.9)
        self.assertEqual(record.confidence, 0.84)
        # Sin contexto, un score alto requiere aprobación en lugar de aislar.
        self.assertEqual(record.decision_type, DecisionType.APPROVAL_REQUIRED)
        self.assertIn("RAG no disponible (ConnectionError); se analizó sin contexto", record.errors)

    def test_rag_unexpected_result_is_treated_as_unavailable(self):
        record = self.run_alert(
            retriever=FakeRetriever(result={"results": []}),
            model=FakeModel(model_answer(precedent_ids=[])),
        )
        self.assertFalse(record.rag_available)
        self.assertEqual(record.decision_type, DecisionType.APPROVAL_REQUIRED)

    def test_precedents_cannot_be_cited_without_rag(self):
        record = self.run_alert(retriever=FakeRetriever(error=ConnectionError()))
        self.assertEqual(record.status, AnalysisStatus.FAILED)
        self.assert_no_proposal(record)

    def test_cap_must_stay_below_policy_threshold(self):
        with self.assertRaises(ValueError):
            self.make_agent(config=AgentConfig(degraded_confidence_cap=0.9))
        strict_policy = PolicyConfig(high_confidence_min=0.95)
        config = AgentConfig.for_policy(strict_policy)
        self.assertEqual(config.degraded_confidence_cap, 0.94)
        self.make_agent(policy=SpyPolicy(PolicyEngine(strict_policy)), config=config)


class InputTests(AgentTestCase):
    def test_invalid_alert_stops_before_rag(self):
        cases = {
            "campo desconocido": alert_payload(untrusted_command="docker rm -f backend"),
            "destino sin IP": alert_payload(target_ip="backend"),
            "origen sin IP": alert_payload(source_ip="backend"),
            "score fuera de rango": alert_payload(anomaly_score=1.5),
            "JSON inválido": "{no es json",
            "tipo no admitido": 42,
            "sin alerta": None,
            "instancia sin validar": valid_alert().model_copy(update={"target_ip": "backend"}),
        }
        for name, raw in cases.items():
            with self.subTest(case=name):
                record = self.run_alert(raw)
                self.assertEqual(record.status, AnalysisStatus.INVALID_INPUT)
                self.assertEqual(self.retriever.queries, [])
                self.assertEqual(self.model.prompts, [])
                self.assert_no_proposal(record)
                self.assertIsNone(record.alert_id)

    def test_inventory_error_fails_before_rag(self):
        record = self.run_alert(inventory=FakeInventory(error=ConnectionError()))
        self.assertEqual(record.status, AnalysisStatus.FAILED)
        self.assertEqual(self.retriever.queries, [])
        self.assert_no_proposal(record)
        self.assertEqual(record.host_ip, "172.19.0.6")

    def test_inventory_must_answer_for_the_alert_host(self):
        other = HostInfo(ip="172.19.0.8", name="client-c", kind=HostKind.REGISTERED)
        record = self.run_alert(inventory=FakeInventory(result=other))
        self.assertEqual(record.status, AnalysisStatus.FAILED)
        self.assert_no_proposal(record)


class PolicyTests(AgentTestCase):
    def test_origin_that_cannot_be_isolated_has_no_target(self):
        for source_ip, kind in (
            ("172.19.0.2", HostKind.REGISTERED),  # protegido por la lista de la política
            ("172.19.0.99", HostKind.UNREGISTERED),
        ):
            with self.subTest(source_ip=source_ip):
                record = self.run_alert(valid_alert(source_ip=source_ip))
                self.assertIs(self.policy.proposals[0].host_kind, kind)
                self.assertEqual(record.decision_type, DecisionType.ESCALATED)
                self.assertIsNone(record.target_host_id)

    def test_external_origin_is_proposed_for_blocking(self):
        record = self.run_alert(valid_alert(source_ip="203.0.113.25"))
        self.assertEqual((record.action, record.host_name), ("block_ip", None))
        self.assertEqual(self.policy.proposals[0].host_id, "203.0.113.25")
        self.assertEqual(record.decision_type, DecisionType.APPROVAL_REQUIRED)

    def test_protected_target_does_not_prevent_containing_the_origin(self):
        record = self.run_alert(valid_alert(target_ip="172.19.0.2"))
        self.assertEqual(self.policy.proposals[0].host_id, "attacker")
        self.assertEqual(record.decision_type, DecisionType.AUTONOMOUS)

    def test_model_ttl_is_validated_by_policy(self):
        record = self.run_alert(model=FakeModel(model_answer(ttl_min=999)))
        self.assertEqual(len(self.policy.proposals), 1)
        self.assertEqual(record.decision_type, DecisionType.REJECTED)
        self.assertIn("TTL", record.decision_reason)

    def test_policy_error_fails_safely(self):
        record = self.run_alert(policy=SpyPolicy(error=RuntimeError("bug")))
        self.assertEqual(record.status, AnalysisStatus.FAILED)
        self.assertIsNone(record.decision_type)
        self.assertEqual(record.errors, ("El Policy Engine falló (RuntimeError)",))

    def test_proposal_can_only_flow_to_policy(self):
        edges = self.make_agent().graph.get_graph().edges
        targets = {edge.target for edge in edges if edge.source == GENERATE}
        self.assertEqual(targets, {EVALUATE})

    def test_recorder_failure_is_not_hidden(self):
        agent = self.make_agent(recorder=FailingRecorder())
        with self.assertRaises(ConnectionError):
            agent.analyze(valid_alert())


class IsolationTests(unittest.TestCase):
    def test_agent_code_does_not_import_containment(self):
        imported = set()
        for path in AGENT_DIR.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    imported.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    imported.add(node.module)
        self.assertNotIn("app.containment", imported)
        self.assertNotIn("docker", imported)

    def test_importing_agent_loads_no_actuation_or_heavy_modules(self):
        code = (
            "import sys, app.agent, app.agent.adapters; "
            "print(','.join(m for m in ('app.containment', 'docker', 'chromadb', 'openai') if m in sys.modules))"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=BACKEND_DIR,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(result.stdout.strip(), "")


class AdapterTests(unittest.TestCase):
    @staticmethod
    def fake_openai(message):
        calls = []

        def create(**kwargs):
            calls.append(kwargs)
            return SimpleNamespace(choices=[SimpleNamespace(message=message)] if message else [])

        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        return client, calls

    def test_openai_model_sends_no_tools(self):
        message = SimpleNamespace(content=model_answer(), tool_calls=None)
        client, calls = self.fake_openai(message)
        answer = OpenAIChatModel(client, "modelo-prueba").complete("sistema", "usuario")
        self.assertEqual(answer, model_answer())
        kwargs = calls[0]
        self.assertNotIn("tools", kwargs)
        self.assertNotIn("functions", kwargs)
        self.assertEqual(kwargs["response_format"], {"type": "json_object"})
        self.assertEqual(kwargs["model"], "modelo-prueba")
        self.assertEqual([m["role"] for m in kwargs["messages"]], ["system", "user"])

    def test_openai_model_rejects_tool_calls_and_empty_answers(self):
        for message in (
            SimpleNamespace(content=None, tool_calls=[{"name": "docker"}]),
            SimpleNamespace(content=None, tool_calls=None),
            None,
        ):
            with self.subTest(message=message):
                client, _ = self.fake_openai(message)
                with self.assertRaises(ValueError):
                    OpenAIChatModel(client, "modelo-prueba").complete("sistema", "usuario")

    def test_knowledge_base_retriever_passes_only_relevant_documents(self):
        def hit(doc_id, rank):
            return SimpleNamespace(
                doc_id=doc_id,
                title=doc_id,
                kind="incidente",
                rank=rank,
                semantic_similarity=0.5,
                text=f"texto {doc_id}",
            )

        calls = []

        def search(query, top_k):
            calls.append((query, top_k))
            return SimpleNamespace(
                query=query,
                relevant=True,
                results=[hit("Incidente_001", 1)],
                discarded=[hit("Incidente_004", 2)],
            )

        context = KnowledgeBaseRetriever(SimpleNamespace(search=search), top_k=3).retrieve(
            "escaneo"
        )
        self.assertEqual(calls, [("escaneo", 3)])
        self.assertEqual([doc.doc_id for doc in context.documents], ["Incidente_001"])

    def test_openai_model_requires_model_and_key(self):
        for values in ({"OPENAI_API_KEY": "clave-prueba"}, {"AGENT_MODEL": "modelo-prueba"}):
            with self.subTest(values=sorted(values)):
                with mock.patch.dict(os.environ, values, clear=True):
                    with self.assertRaises(ValueError):
                        OpenAIChatModel.from_env()

    def test_static_inventory(self):
        inventory = StaticHostInventory({"172.19.0.6": " client-b "})
        self.assertEqual(
            inventory.resolve("172.19.0.6"),
            HostInfo(ip="172.19.0.6", name="client-b", kind=HostKind.REGISTERED),
        )
        self.assertIs(inventory.resolve("172.19.0.99").kind, HostKind.UNREGISTERED)
        self.assertIs(inventory.resolve("203.0.113.25").kind, HostKind.EXTERNAL)
        for hosts in ({"backend": "backend"}, {"172.19.0.6": " "}):
            with self.subTest(hosts=hosts):
                with self.assertRaises(ValueError):
                    StaticHostInventory(hosts)


if __name__ == "__main__":
    unittest.main()
