"""Fusión de rankings mediante Reciprocal Rank Fusion (Cormack et al., 2009).

RRF combina posiciones en lugar de puntuaciones, lo que permite unir similitudes
léxicas y semánticas, cuyas escalas no son comparables. Criterios aplicados:

  * Un documento suma 1 / (k + posición) en cada ranking en el que participa.
  * Solo participa si su similitud es mayor que cero. De lo contrario, los documentos
    sin términos en común puntuarían según un orden arbitrario.
  * Los empates se resuelven con CombSUM, el promedio de las similitudes con
    normalización mín-máx, y en última instancia por identificador, de modo que el
    resultado es siempre determinista.

Son los mismos criterios empleados en rag_eval/; modificarlos invalida sus resultados.
"""

from __future__ import annotations


def _minmax(scores: dict[str, float]) -> dict[str, float]:
    if not scores:
        return {}
    lo, hi = min(scores.values()), max(scores.values())
    return {d: (s - lo) / (hi - lo) if hi > lo else 0.0 for d, s in scores.items()}


def rrf_fuse(rankings: list[dict[str, float]], k: int = 60) -> list[tuple[str, float]]:
    """Combina rankings ``{documento: similitud}`` en una lista ordenada por relevancia."""
    docs = sorted({d for r in rankings for d in r})
    positions = []
    for r in rankings:
        voters = sorted((d for d in r if r[d] > 0), key=lambda d: (-r[d], d))
        positions.append({d: i for i, d in enumerate(voters, 1)})
    # El redondeo evita que el error de coma flotante rompa un empate real.
    rrf = {d: round(sum(1.0 / (k + p[d]) for p in positions if d in p), 12) for d in docs}
    normalized = [_minmax(r) for r in rankings]
    combsum = {d: sum(n.get(d, 0.0) for n in normalized) / len(rankings) for d in docs}
    order = sorted(docs, key=lambda d: (-rrf[d], -combsum[d], d))
    return [(d, rrf[d]) for d in order]
