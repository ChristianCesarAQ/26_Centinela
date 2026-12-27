#!/usr/bin/env python3
"""
Evalúa la búsqueda híbrida (léxica + semántica) a partir del JSON que genera
comparar_embeddings.py, sin volver a ejecutar los modelos.

Fusiona los rankings por documento de varios sistemas con dos métodos:
  * RRF (Reciprocal Rank Fusion): cada documento suma 1/(k + posición) en cada
    ranking. k = 60 es el valor estándar (Cormack et al., 2009). Los empates
    exactos se resuelven con CombSUM.
  * CombSUM: promedio de las similitudes normalizadas (mín-máx por consulta).

Solo usa la biblioteca estándar de Python.

Uso, desde la carpeta backend/:
    python rag_eval/fusionar_resultados.py rag_eval/resultados/eval_AAAAMMDD_HHMMSS.json
    python rag_eval/fusionar_resultados.py <json> --estrategia documento

Escribe <json>_hibrido_<estrategia>.md junto al JSON.
"""

from __future__ import annotations

import argparse
import json
import sys
from math import comb
from pathlib import Path

# Las combinaciones planteadas se fijaron antes de conocer los resultados y constituyen la
# hipótesis principal. Las exploratorias se informan por transparencia, pero no deben
# usarse para elegir: seleccionar la mejor entre muchas sobrestima su calidad.
PLANTEADAS = [("lexico", "minilm-multi"), ("lexico", "e5-multi")]
EXPLORATORIAS = [("minilm-multi", "e5-multi"), ("lexico", "minilm-multi", "e5-multi")]
SEMANTICOS = ("minilm-multi", "e5-multi", "minilm-en")


def cargar(ruta: Path, estrategia: str):
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.exit(f"ERROR: no existe {ruta}")
    consultas = datos["consultas"]
    rankings = {
        c["clave"]: {f["id"]: f["ranking"] for f in c["filas"]}
        for c in datos["combinaciones"]
        if c["estrategia"] == estrategia
    }
    if not rankings:
        sys.exit(f"ERROR: el JSON no tiene resultados con la estrategia '{estrategia}'")
    return datos, consultas, rankings


def normalizar(ranking: list[dict]) -> dict[str, float]:
    sims = [r["similitud"] for r in ranking]
    lo, hi = min(sims), max(sims)
    return {r["doc"]: (r["similitud"] - lo) / (hi - lo) if hi > lo else 0.0 for r in ranking}


def fusionar(rankings: list[list[dict]], metodo: str, k: int) -> tuple[list[str], bool]:
    """Devuelve los documentos en orden fusionado e indica si hubo empate en cabeza."""
    docs = [r["doc"] for r in rankings[0]]
    normas = [normalizar(rk) for rk in rankings]
    combsum = {d: sum(n[d] for n in normas) / len(normas) for d in docs}
    if metodo == "combsum":
        return sorted(docs, key=lambda d: (-combsum[d], d)), False
    posiciones = [{r["doc"]: i for i, r in enumerate(rk, 1)} for rk in rankings]
    rrf = {d: round(sum(1 / (k + p[d]) for p in posiciones), 12) for d in docs}
    orden = sorted(docs, key=lambda d: (-rrf[d], -combsum[d], d))
    return orden, rrf[orden[0]] == rrf[orden[1]]


def evaluar(orden_por_consulta: dict[str, list[str]], consultas: list[dict]) -> dict:
    pos = [c for c in consultas if c["relevantes"]]
    filas = {}
    for c in pos:
        rango = next(
            i for i, d in enumerate(orden_por_consulta[c["id"]], 1) if d in c["relevantes"]
        )
        filas[c["id"]] = rango
    n = len(pos)
    por_tipo: dict[str, list[int]] = {}
    for c in pos:
        t = por_tipo.setdefault(c["tipo"], [0, 0])
        t[0] += int(filas[c["id"]] == 1)
        t[1] += 1
    return {
        "rangos": filas,
        "aciertos": {q for q, r in filas.items() if r == 1},
        "hit1": sum(r == 1 for r in filas.values()) / n,
        "hit3": sum(r <= 3 for r in filas.values()) / n,
        "mrr": sum(1 / r for r in filas.values()) / n,
        "por_tipo": por_tipo,
    }


def mcnemar(a: set[str], b: set[str]) -> tuple[int, int, float]:
    """Prueba exacta de McNemar bilateral: aciertos exclusivos de A, de B y valor p."""
    gana, pierde = len(a - b), len(b - a)
    n = gana + pierde
    if n == 0:
        return gana, pierde, 1.0
    p = 2 * sum(comb(n, i) for i in range(min(gana, pierde) + 1)) / 2**n
    return gana, pierde, min(1.0, p)


def umbral_hibrido(orden: dict[str, list[str]], ev: dict, consultas: list[dict], sem: dict) -> dict:
    """Evalúa si un umbral semántico distingue los aciertos de las consultas sin respuesta.

    De ello depende poder descartar el contexto cuando no existe un precedente.
    """
    sim = {q: {r["doc"]: r["similitud"] for r in rk} for q, rk in sem.items()}
    aciertos = [sim[c["id"]][orden[c["id"]][0]] for c in consultas if c["id"] in ev["aciertos"]]
    negativas = [sim[c["id"]][orden[c["id"]][0]] for c in consultas if not c["relevantes"]]
    if not aciertos or not negativas:
        return {"min_acierto": None, "max_neg": None, "umbral": None}
    lo, hi = min(aciertos), max(negativas)
    return {
        "min_acierto": lo,
        "max_neg": hi,
        "umbral": round((lo + hi) / 2, 3) if hi < lo else None,
    }


def main() -> None:
    p = argparse.ArgumentParser(
        description="Evalua la busqueda hibrida a partir del JSON de comparar_embeddings.py"
    )
    p.add_argument("json", type=Path)
    p.add_argument("--estrategia", default="secciones", choices=["secciones", "documento"])
    p.add_argument("--k", type=int, default=60, help="constante de RRF (por defecto 60)")
    args = p.parse_args()

    datos, consultas, rankings = cargar(args.json, args.estrategia)
    ids = [c["id"] for c in consultas]
    pos = [c for c in consultas if c["relevantes"]]

    individuales = {
        s: evaluar({q: [r["doc"] for r in rankings[s][q]] for q in ids}, consultas)
        for s in rankings
    }
    resultados = []
    for grupo, combos in (("planteada", PLANTEADAS), ("exploratoria", EXPLORATORIAS)):
        for sistemas in combos:
            if not all(s in rankings for s in sistemas):
                continue
            for metodo in ("rrf", "combsum"):
                orden, empates = {}, 0
                for q in ids:
                    orden[q], empate = fusionar([rankings[s][q] for s in sistemas], metodo, args.k)
                    empates += empate and q in {c["id"] for c in pos}
                ev = evaluar(orden, consultas)
                semantico = next((s for s in sistemas if s in SEMANTICOS), None)
                resultados.append(
                    {
                        "nombre": "+".join(sistemas),
                        "grupo": grupo,
                        "metodo": metodo,
                        "sistemas": sistemas,
                        "eval": ev,
                        "empates": empates,
                        "orden": orden,
                        "vs": {
                            s: mcnemar(ev["aciertos"], individuales[s]["aciertos"])
                            for s in sistemas
                        },
                        "umbral": umbral_hibrido(orden, ev, consultas, rankings[semantico])
                        if semantico
                        else None,
                    }
                )

    # La consola omite las tildes por compatibilidad con terminales sin UTF-8.
    print(f"Estrategia: {args.estrategia} | RRF k={args.k} | {len(pos)} consultas con respuesta\n")
    print(f"{'sistema':<38} {'metodo':<8} {'Hit@1':>6} {'Hit@3':>6} {'MRR':>5}  comparacion")
    for s, ev in individuales.items():
        print(f"{s:<38} {'-':<8} {ev['hit1']:>6.2f} {ev['hit3']:>6.2f} {ev['mrr']:>5.2f}")
    for r in resultados:
        ev = r["eval"]
        vs = "  ".join(f"vs {s}: +{g}/-{pp}" for s, (g, pp, _) in r["vs"].items())
        marca = "" if r["grupo"] == "planteada" else " (expl.)"
        print(
            f"{r['nombre'] + marca:<38} {r['metodo']:<8} {ev['hit1']:>6.2f} {ev['hit3']:>6.2f} {ev['mrr']:>5.2f}  {vs}"
        )

    ruta_md = args.json.with_name(f"{args.json.stem}_hibrido_{args.estrategia}.md")
    ruta_md.write_text(markdown(args, datos, consultas, individuales, resultados), encoding="utf-8")
    print(f"\nInforme: {ruta_md.name}")


def markdown(args, datos, consultas, individuales, resultados) -> str:
    pos = [c for c in consultas if c["relevantes"]]
    tipos = [
        t for t in ("sensor", "administrador", "parafrasis") if any(c["tipo"] == t for c in pos)
    ]
    L = []
    a = L.append
    a(f"# Búsqueda híbrida — Centinela-IA ({args.estrategia})\n")
    a(f"- **Fuente:** `{args.json.name}` (mismas consultas y rankings que el informe de modelos)")
    a(
        f"- **Métodos:** RRF con k = {args.k} (empates resueltos por CombSUM) y CombSUM con normalización mín-máx por consulta"
    )
    a(f"- **Consultas con respuesta:** {len(pos)}\n")

    a("## 1. Resultados\n")
    a(
        "| Sistema | Tipo | Método | Hit@1 | Hit@3 | MRR | "
        + " | ".join(tipos)
        + " | Empates resueltos |"
    )
    a("|---|---|---|---|---|---|" + "---|" * len(tipos) + "---|")
    for s, ev in individuales.items():
        celdas = " | ".join(
            f"{ev['por_tipo'].get(t, [0, 0])[0]}/{ev['por_tipo'].get(t, [0, 0])[1]}" for t in tipos
        )
        a(
            f"| {s} | individual | — | {ev['hit1']:.2f} | {ev['hit3']:.2f} | {ev['mrr']:.2f} | {celdas} | — |"
        )
    for r in resultados:
        ev = r["eval"]
        celdas = " | ".join(
            f"{ev['por_tipo'].get(t, [0, 0])[0]}/{ev['por_tipo'].get(t, [0, 0])[1]}" for t in tipos
        )
        empates = r["empates"] if r["metodo"] == "rrf" else "—"
        a(
            f"| {r['nombre']} | {r['grupo']} | {r['metodo'].upper()} | {ev['hit1']:.2f} | {ev['hit3']:.2f} | "
            f"{ev['mrr']:.2f} | {celdas} | {empates} |"
        )
    a(
        "\n> **Planteada:** combinación definida antes de ver los resultados. **Exploratoria:** se reporta, "
        "pero elegir la mejor entre varias combinaciones infla su resultado. **Empates resueltos:** "
        "consultas en que RRF dejó empatado el primer puesto y decidió CombSUM.\n"
    )

    a("## 2. Comparación consulta a consulta\n")
    a(
        "Consultas que la fusión acierta y el sistema individual no (**gana**), y al revés (**pierde**). "
        "El valor p es el de la prueba exacta de McNemar (bilateral).\n"
    )
    a("| Fusión | Método | Frente a | Gana | Pierde | p |")
    a("|---|---|---|---|---|---|")
    for r in resultados:
        for s, (g, pp, pv) in r["vs"].items():
            a(f"| {r['nombre']} | {r['metodo'].upper()} | {s} | {g} | {pp} | {pv:.2f} |")
    n = len(pos)
    a(
        f"\nCon {n} consultas, diferencias de este tamaño no son estadísticamente significativas: "
        "para llegar a p < 0,05 la fusión tendría que, por ejemplo, ganar 6 consultas sin perder ninguna. "
        "Los resultados indican una dirección, no la demuestran.\n"
    )

    a("## 3. Posición del documento esperado\n")
    cols = list(individuales) + [
        f"{r['nombre']} ({r['metodo'].upper()})" for r in resultados if r["grupo"] == "planteada"
    ]
    a("| Consulta | Esperado | " + " | ".join(f"`{c}`" for c in cols) + " |")
    a("|---|---|" + "---|" * len(cols))
    for c in pos:
        celdas = [individuales[s]["rangos"][c["id"]] for s in individuales]
        celdas += [r["eval"]["rangos"][c["id"]] for r in resultados if r["grupo"] == "planteada"]
        a(
            f"| {c['id']} | {', '.join(c['relevantes'])} | "
            + " | ".join("1" if x == 1 else f"**{x}**" for x in celdas)
            + " |"
        )
    a("")

    a("## 4. Umbral para descartar contexto irrelevante\n")
    a("Se usa la similitud del componente semántico para el primer documento de la fusión.\n")
    a(
        "| Fusión | Método | Componente semántico | Menor similitud de un acierto | Mayor similitud sin respuesta | Umbral sugerido |"
    )
    a("|---|---|---|---|---|---|")
    for r in resultados:
        u = r["umbral"]
        if not u:
            continue
        sem = next(s for s in r["sistemas"] if s in SEMANTICOS)

        def f(x):
            return "-" if x is None else f"{x:.3f}"

        a(
            f"| {r['nombre']} | {r['metodo'].upper()} | {sem} | {f(u['min_acierto'])} | {f(u['max_neg'])} | "
            f"{f(u['umbral']) if u['umbral'] is not None else 'no separa'} |"
        )
    a("")
    return "\n".join(L)


if __name__ == "__main__":
    main()
