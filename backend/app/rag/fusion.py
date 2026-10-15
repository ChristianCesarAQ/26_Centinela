"""Fusión de rankings por Reciprocal Rank Fusion (Cormack et al., 2009).

Reglas, las mismas que produjeron los resultados de rag_eval/:
  * Cada documento suma 1 / (k + posición) en cada ranking donde aparece.
  * Solo votan los documentos con similitud > 0: un documento sin ninguna
    palabra en común con la consulta no recibe voto léxico (así no depende
    del orden arbitrario de los empates en cero).
  * Si RRF empata, decide CombSUM: promedio de las similitudes normalizadas
    mín-máx sobre todos los documentos de cada ranking (ceros incluidos).
  * Último desempate: el id del documento, para que el orden sea determinista.
"""

from __future__ import annotations


def _minmax(scores: dict[str, float]) -> dict[str, float]:
    if not scores:
        return {}
    lo, hi = min(scores.values()), max(scores.values())
    return {d: (s - lo) / (hi - lo) if hi > lo else 0.0 for d, s in scores.items()}


def rrf_fuse(rankings: list[dict[str, float]], k: int = 60) -> list[tuple[str, float]]:
    """Fusiona varios rankings {documento: similitud}.

    Devuelve [(documento, puntaje_rrf)] ordenado de mejor a peor. Un documento
    ausente de un ranking no suma nada en él.
    """
    docs = sorted({d for r in rankings for d in r})
    positions = []
    for r in rankings:
        voters = sorted((d for d in r if r[d] > 0), key=lambda d: (-r[d], d))
        positions.append({d: i for i, d in enumerate(voters, 1)})
    # Redondeo para que dos sumas iguales no difieran por error de punto flotante.
    rrf = {d: round(sum(1.0 / (k + p[d]) for p in positions if d in p), 12) for d in docs}
    normalized = [_minmax(r) for r in rankings]
    combsum = {d: sum(n.get(d, 0.0) for n in normalized) / len(rankings) for d in docs}
    order = sorted(docs, key=lambda d: (-rrf[d], -combsum[d], d))
    return [(d, rrf[d]) for d in order]
