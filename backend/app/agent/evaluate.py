"""Evaluación de las decisiones sobre alertas etiquetadas.

Uso, desde la carpeta backend/:
    python -m app.agent.evaluate --estimate           tamaño de las consultas, sin enviarlas
    python -m app.agent.evaluate --collect 3          consulta al modelo configurado, 3 veces
    python -m app.agent.evaluate                      compara límites con lo ya recogido
    python -m app.agent.evaluate --check              falla si la política aísla a un inocente

Las respuestas se guardan en ``decision_eval/responses.json``, de modo que comparar límites
no vuelve a consultar al modelo. Se usan el agente, el RAG y los prompts de producción.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import NAMESPACE_URL, uuid5

from app.alerts import AnomalyAlert
from app.config import AgentSettings
from app.policy import ActionProposal, DecisionType, PolicyConfig, PolicyEngine

from .adapters import (
    InMemoryAnalysisRecorder,
    KnowledgeBaseRetriever,
    OpenAIChatModel,
    StaticHostInventory,
)
from .graph import AlertAgent
from .models import PreviousAlert
from .ports import AgentDependencies

if TYPE_CHECKING:
    from app.rag import KnowledgeBase

DATA = Path(__file__).resolve().parents[2] / "decision_eval"
START = datetime(2026, 1, 1, tzinfo=UTC)
WINDOW = timedelta(seconds=10)
PARALLEL_REQUESTS = 8
# De mayor a menor protección; la mejor decisión de un ataque es la primera que alcance.
OUTCOMES = (DecisionType.AUTONOMOUS, DecisionType.APPROVAL_REQUIRED, DecisionType.LOG_ONLY)


@dataclasses.dataclass(frozen=True)
class Case:
    """Alerta etiquetada y las anteriores que el agente conocería."""

    alert: AnomalyAlert
    profile: str
    attack: str | None  # identifica el ataque; None si la actividad era legítima
    previous: tuple[PreviousAlert, ...]


def load_cases(path: Path = DATA / "alerts.json") -> list[Case]:
    cases: list[Case] = []
    for index, item in enumerate(json.loads(path.read_text(encoding="utf-8"))["alerts"]):
        observed = START + timedelta(seconds=item["observed_s"])
        alert = AnomalyAlert(
            alert_id=uuid5(NAMESPACE_URL, f"centinela-eval-{index}"),
            sensor_id="sensor-eval",
            source_ip=item["source_ip"],
            target_ip=item["target_ip"],
            window_start=observed - WINDOW,
            observed_at=observed,
            window_end=observed,
            anomaly_score=item["score"],
            features=item["features"],
        )
        attack = None
        if item["attack_s"] is not None:
            attack = f"{item['source_ip']}@{item['attack_s']}"
        # Un equipo atacante solo aporta las alertas del mismo ataque: en producción, el
        # primero podría haberlo aislado y el siguiente no habría ocurrido.
        previous = tuple(
            PreviousAlert(
                observed_at=case.alert.observed_at,
                anomaly_score=case.alert.anomaly_score,
                dst_ports_distinct=case.alert.features.dst_ports_distinct,
                dst_ips_distinct=case.alert.features.dst_ips_distinct,
                failed_connections=case.alert.features.failed_connections,
            )
            for case in reversed(cases)
            if case.alert.source_ip == alert.source_ip and case.attack == attack
        )[:5]
        cases.append(Case(alert, item["profile"], attack, previous))
    return cases


class _FixedHistory:
    def __init__(self, cases: list[Case]) -> None:
        self._previous = {case.alert.alert_id: case.previous for case in cases}

    def previous(self, alert: AnomalyAlert) -> tuple[PreviousAlert, ...]:
        return self._previous[alert.alert_id]


class _RecordingModel:
    """Anota el tamaño de los prompts y devuelve una respuesta válida sin consultar a nadie."""

    def __init__(self) -> None:
        self.characters: list[int] = []

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.characters.append(len(system_prompt) + len(user_prompt))
        return json.dumps(
            {"action": "quarantine_host", "confidence": 0.5, "rationale": "Estimación."}
        )


def analyze(cases: list[Case], model, knowledge_base: KnowledgeBase) -> list[float | None]:
    """Confianza que da el modelo a cada caso; None si no hubo una respuesta válida."""
    # Nombres neutros: el perfil del equipo no debe llegar al modelo.
    addresses = sorted({str(case.alert.source_ip) for case in cases})
    inventory = StaticHostInventory({ip: f"equipo-{n}" for n, ip in enumerate(addresses, 1)})
    history = _FixedHistory(cases)

    def confidence(case: Case) -> float | None:
        agent = AlertAgent(
            AgentDependencies(
                retriever=KnowledgeBaseRetriever(knowledge_base),
                model=model,
                policy=PolicyEngine(clock=lambda: case.alert.observed_at),
                inventory=inventory,
                recorder=InMemoryAnalysisRecorder(),
                clock=lambda: case.alert.observed_at,
                history=history,
            )
        )
        return agent.analyze(case.alert).model_confidence

    with ThreadPoolExecutor(PARALLEL_REQUESTS) as pool:
        return list(pool.map(confidence, cases))


def collect(cases: list[Case], repeats: int, path: Path) -> None:
    """Consulta al modelo y guarda tras cada repetición, para no perder lo ya recogido."""
    model = OpenAIChatModel.from_env()
    knowledge_base = _knowledge_base()
    confidences: list[list[float | None]] = [[] for _ in cases]
    for repeat in range(1, repeats + 1):
        for values, value in zip(confidences, analyze(cases, model, knowledge_base), strict=True):
            values.append(value)
        data = {
            "model": AgentSettings().model,
            "collected_at": datetime.now(UTC).date().isoformat(),
            "confidences": confidences,
        }
        path.write_text(json.dumps(data) + "\n", encoding="utf-8")
        invalid = sum(values[-1] is None for values in confidences)
        print(f"Repetición {repeat} de {repeats}: {invalid} respuestas no válidas", flush=True)


def _knowledge_base() -> KnowledgeBase:
    from app.rag import KnowledgeBase, RagConfig  # diferido: el informe no necesita el RAG

    return KnowledgeBase(dataclasses.replace(RagConfig.from_env(), chroma_dir=None))


def decide(case: Case, confidence: float | None, config: PolicyConfig) -> DecisionType:
    """Decisión del motor real para una confianza ya obtenida."""
    if confidence is None:  # el análisis fallido se reintenta y acaba en manos de una persona
        return DecisionType.APPROVAL_REQUIRED
    engine = PolicyEngine(config, clock=lambda: case.alert.observed_at)
    return engine.evaluate(
        ActionProposal(
            action="quarantine_host",
            host_id="equipo",
            anomaly_score=case.alert.anomaly_score,
            dst_ports_distinct=case.alert.features.dst_ports_distinct,
            confidence=confidence,
            ttl_min=None,
            reversible=True,
            observed_at=case.alert.observed_at,
        )
    ).decision.type


def summarize(
    cases: list[Case], confidences: list[list[float | None]], config: PolicyConfig
) -> dict[str, Counter]:
    """Cuenta el resultado de cada ataque y de cada alerta legítima, en todas las repeticiones.

    De un ataque interesa su decisión más protectora; en la actividad legítima, cada alerta
    es una molestia o un aislamiento injusto por sí misma.
    """
    attacks: dict[tuple[str, int], list[DecisionType]] = defaultdict(list)
    totals = {"attack": Counter(), "legitimate": Counter()}
    for case, values in zip(cases, confidences, strict=True):
        for repeat, value in enumerate(values):
            decision = decide(case, value, config)
            if case.attack is None:
                totals["legitimate"][decision] += 1
            else:
                attacks[case.attack, repeat].append(decision)
    for decisions in attacks.values():
        totals["attack"][min(decisions, key=OUTCOMES.index)] += 1
    return totals


def model_influence(
    cases: list[Case], confidences: list[list[float | None]], config: PolicyConfig
) -> Counter[tuple[str, DecisionType, DecisionType]]:
    """Cuenta las respuestas que cambian la decisión que tomarían las reglas por sí solas.

    Equivale a fijar la confianza en 1: solo deciden el score y los puertos. Cada clave
    indica si era un ataque, la decisión de las reglas y la decisión con el modelo.
    """
    changes: Counter[tuple[str, DecisionType, DecisionType]] = Counter()
    for case, values in zip(cases, confidences, strict=True):
        rules_only = decide(case, 1.0, config)
        for value in values:
            decision = decide(case, value, config)
            if decision != rules_only:
                changes["attack" if case.attack else "legitimate", rules_only, decision] += 1
    return changes


def regressions(
    cases: list[Case], confidences: list[list[float | None]], config: PolicyConfig
) -> list[str]:
    """Incumplimientos de los mínimos que se exigen a la política."""
    problems = []
    isolated = summarize(cases, confidences, config)["legitimate"][DecisionType.AUTONOMOUS]
    if isolated:
        problems.append(f"Se aíslan sin aprobación {isolated} alertas legítimas")
    fast = [index for index, case in enumerate(cases) if case.profile == "fast_scan"]
    outcomes = summarize(
        [cases[index] for index in fast], [confidences[index] for index in fast], config
    )["attack"]
    if outcomes.total() != outcomes[DecisionType.AUTONOMOUS]:
        problems.append("Algún escaneo rápido no se aísla de forma autónoma")
    return problems


def report(cases: list[Case], confidences: list[list[float | None]]) -> None:
    current = PolicyConfig()
    repeats = len(confidences[0])

    def show(label: str, config: PolicyConfig, values=confidences) -> None:
        totals = summarize(cases, values, config)
        cells = (
            totals[kind][outcome] / repeats
            for kind in ("attack", "legitimate")
            for outcome in OUTCOMES
        )
        mark = "  <- actual" if config == current and values is confidences else ""
        print(f"{label:<14}" + "".join(f"{cell:>9.1f}" for cell in cells) + mark)

    print(f"{len(cases)} alertas, {repeats} repeticiones. Media por repetición.")
    header = f"{'':<14}" + "".join(f"{name:>9}" for name in ("aislado", "aprobar", "registro") * 2)
    groups = f"{'':<14}{'ataques':>18}{'actividad legítima':>32}"

    print(f"\nMínimo de puertos para aislar sin aprobación\n{groups}\n{header}")
    for ports in (0, 8, 10, current.autonomous_ports_min, 20, 30, 100):
        show(f"{ports}", dataclasses.replace(current, autonomous_ports_min=ports))

    print(f"\nConfianza para aprobar / aislar, sin mínimo de puertos\n{groups}\n{header}")
    for medium in (0.3, 0.5, 0.6, 0.7):
        for high in (0.75, 0.85, 0.9, 0.95):
            config = dataclasses.replace(
                current,
                medium_confidence_min=medium,
                high_confidence_min=high,
                autonomous_ports_min=0,
            )
            show(f"{medium:.2f} / {high:.2f}", config)

    print(f"\nAportación del modelo de lenguaje a la decisión\n{groups}\n{header}")
    show("con modelo", current)
    accepted = [[1.0] * repeats for _ in cases]
    show("solo reglas", current, accepted)
    show("solo reglas *", dataclasses.replace(current, autonomous_ports_min=0), accepted)
    print("* sin mínimo de puertos; con modelo equivale a la primera fila de la primera tabla")
    changes = model_influence(cases, confidences, current)
    print(f"El modelo cambia {changes.total()} de {len(cases) * repeats} decisiones")
    for (kind, before, after), count in changes.items():
        origin = "ataque" if kind == "attack" else "legítimo"
        print(f"  {origin}: {before.value} -> {after.value}  n={count}")

    by_profile: dict[str, list[float]] = defaultdict(list)
    for case, values in zip(cases, confidences, strict=True):
        kind = case.profile if case.attack else f"{case.profile} (legítimo)"
        by_profile[kind] += [value for value in values if value is not None]
    print("\nconfianza por tipo de actividad (mínima, media, máxima)")
    for kind, values in sorted(by_profile.items()):
        mean = sum(values) / len(values)
        print(f"  {kind:<24} {min(values):.2f}  {mean:.2f}  {max(values):.2f}  n={len(values)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--estimate", action="store_true")
    mode.add_argument("--collect", type=int, metavar="N")
    mode.add_argument("--check", action="store_true")
    options = parser.parse_args()
    cases = load_cases()
    responses = DATA / "responses.json"
    if options.estimate:
        model = _RecordingModel()
        analyze(cases, model, _knowledge_base())
        characters = sum(model.characters)
        print(f"{len(model.characters)} consultas por repetición, {characters} caracteres enviados")
        return
    if options.collect:
        collect(cases, options.collect, responses)
    confidences = json.loads(responses.read_text(encoding="utf-8"))["confidences"]
    report(cases, confidences)
    if options.check:
        problems = regressions(cases, confidences, PolicyConfig())
        if problems:
            raise SystemExit("\n".join(["", *problems]))


if __name__ == "__main__":
    main()
