"""Evaluación de regresión del RAG de producción.

Ejecuta la búsqueda real (modelo + Chroma + TF-IDF + fusión) sobre las consultas
de rag_eval/consultas_eval.json y falla si la calidad baja de los mínimos. Sirve
para comprobar que un cambio en el corpus o en el código no empeoró la
recuperación. El índice se arma en memoria: no toca chroma_data/.

Uso, desde la carpeta backend/:
    python -m app.rag.evaluate
    python -m app.rag.evaluate --min-hit1 0.6

Con el corpus y las consultas del 14/10/2026 el resultado esperado es
Hit@1 0.67, Hit@3 1.00 y MRR 0.83 (el mismo que la evaluación de rag_eval/).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path

from .config import BACKEND_DIR, RagConfig
from .knowledge_base import KnowledgeBase

# Mensajes de consola sin tildes: la consola de Windows muestra mal el UTF-8.


def main() -> int:
    p = argparse.ArgumentParser(description="Evaluacion de regresion del RAG de produccion")
    p.add_argument("--queries", type=Path, default=BACKEND_DIR / "rag_eval" / "consultas_eval.json")
    p.add_argument("--min-hit1", type=float, default=0.66, help="Hit@1 minimo aceptable")
    p.add_argument("--min-hit3", type=float, default=1.0, help="Hit@3 minimo aceptable")
    args = p.parse_args()

    config = dataclasses.replace(RagConfig.from_env(), chroma_dir=None)
    kb = KnowledgeBase(config)
    queries = json.loads(args.queries.read_text(encoding="utf-8-sig"))["consultas"]
    unknown = {d for q in queries for d in q["relevantes"]} - set(kb.documents)
    if unknown:
        print(f"ERROR: las consultas esperan documentos que no estan en el corpus: {sorted(unknown)}")
        return 2

    print(f"Modelo: {kb.embedder.name} | {len(kb.documents)} documentos, {len(kb.fragments)} fragmentos"
          f" | umbral {config.threshold}\n")
    print(f"{'id':<4} {'tipo':<14} {'pos':>3}  {'primer resultado':<22} {'sim.sem':>7}  umbral")
    positives, negatives = [], []
    for q in queries:
        hits = kb.rank(q["consulta"])
        top = hits[0]
        passes = (top.semantic_similarity or 0.0) >= config.threshold
        if q["relevantes"]:
            pos = next(h.rank for h in hits if h.doc_id in q["relevantes"])
            positives.append((pos, passes))
            mark = str(pos)
        else:
            negatives.append(passes)
            mark = "-"
        print(f"{q['id']:<4} {q['tipo']:<14} {mark:>3}  {top.doc_id:<22} {top.semantic_similarity or 0:>7.3f}"
              f"  {'pasa' if passes else 'descarta'}")

    n = len(positives)
    hit1 = sum(p == 1 for p, _ in positives) / n
    hit3 = sum(p <= 3 for p, _ in positives) / n
    mrr = sum(1 / p for p, _ in positives) / n
    correct_pass = sum(passes for p, passes in positives if p == 1)
    correct = sum(p == 1 for p, _ in positives)
    print(f"\nHit@1 {hit1:.2f}   Hit@3 {hit3:.2f}   MRR {mrr:.2f}   ({n} consultas con respuesta)")
    print(f"Umbral: deja pasar {correct_pass}/{correct} aciertos y descarta "
          f"{sum(not x for x in negatives)}/{len(negatives)} consultas sin respuesta")

    failures = []
    if hit1 < args.min_hit1:
        failures.append(f"Hit@1 {hit1:.2f} < {args.min_hit1}")
    if hit3 < args.min_hit3:
        failures.append(f"Hit@3 {hit3:.2f} < {args.min_hit3}")
    if failures:
        print("\nREGRESION: " + "; ".join(failures))
        return 1
    print("\nOK: la recuperacion cumple los minimos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
