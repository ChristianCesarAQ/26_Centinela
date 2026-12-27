#!/usr/bin/env python3
"""
Evaluación comparativa de modelos de embeddings para el RAG de Centinela-IA.

Indexa el corpus de backend/knowledge/ en Chroma con cada modelo candidato y
mide su capacidad para recuperar el documento correcto en cada consulta de
consultas_eval.json. Compara dos ejes:

  * Modelo (--modelos): una línea base léxica y tres modelos de
    sentence-transformers.
  * Fragmentación (--estrategias): el documento completo como un solo
    fragmento, o un fragmento por sección.

Uso, desde la carpeta backend/:
    python rag_eval/comparar_embeddings.py
    python rag_eval/comparar_embeddings.py --modelos lexico minilm-multi
    python rag_eval/comparar_embeddings.py --estrategias secciones

El informe se guarda en rag_eval/resultados/ (Markdown + JSON).
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import platform
import re
import sys
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# ChromaDB y transformers leen estas variables al importarse.
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import chromadb
import numpy as np
from chromadb.config import Settings

DIR_SCRIPT = Path(__file__).resolve().parent
DIR_BACKEND = DIR_SCRIPT.parent

# La salida por consola omite las tildes por compatibilidad con terminales sin UTF-8; el
# informe Markdown las conserva.

# Los prefijos se declaran de forma explícita porque forman parte del modelo:
# multilingual-e5 se entrenó con "query: " y "passage: ", y omitirlos reduce su calidad.
CANDIDATOS = {
    "lexico": {
        "tipo": "lexico",
        "modelo": "TF-IDF (numpy)",
        "descripcion": "Línea base sin red neuronal: solo coincidencia de palabras",
    },
    "minilm-en": {
        "tipo": "st",
        "modelo": "sentence-transformers/all-MiniLM-L6-v2",
        "descripcion": "Inglés. Es el modelo que Chroma usa por defecto (el de prueba_chroma.py)",
    },
    "minilm-multi": {
        "tipo": "st",
        "modelo": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "descripcion": "Multilingüe, entrenado para detectar paráfrasis",
    },
    "e5-multi": {
        "tipo": "st",
        "modelo": "intfloat/multilingual-e5-small",
        "prefijo_consulta": "query: ",
        "prefijo_documento": "passage: ",
        "descripcion": "Multilingüe, entrenado para búsqueda; usa prefijos query:/passage:",
    },
}
ESTRATEGIAS = ("documento", "secciones")

# Palabras vacías, sin tildes. Debe coincidir con la lista de app/rag/lexical.py.
PALABRAS_VACIAS = set(
    [
        "a",
        "al",
        "algo",
        "algun",
        "alguna",
        "algunos",
        "ante",
        "antes",
        "asi",
        "aun",
        "como",
        "con",
        "contra",
        "cual",
        "cuando",
        "de",
        "del",
        "desde",
        "donde",
        "durante",
        "e",
        "el",
        "ella",
        "ellas",
        "ellos",
        "en",
        "entre",
        "era",
        "eran",
        "es",
        "esa",
        "esas",
        "ese",
        "eso",
        "esos",
        "esta",
        "estaba",
        "estan",
        "estas",
        "este",
        "esto",
        "estos",
        "fue",
        "fueron",
        "ha",
        "han",
        "hasta",
        "hay",
        "la",
        "las",
        "le",
        "les",
        "lo",
        "los",
        "mas",
        "me",
        "mi",
        "mientras",
        "muy",
        "ni",
        "no",
        "nos",
        "o",
        "otra",
        "otras",
        "otro",
        "otros",
        "para",
        "pero",
        "poco",
        "por",
        "porque",
        "que",
        "quien",
        "se",
        "sea",
        "ser",
        "si",
        "sido",
        "sin",
        "sobre",
        "solo",
        "su",
        "sus",
        "tambien",
        "tan",
        "tanto",
        "te",
        "tiene",
        "tienen",
        "todo",
        "todos",
        "tu",
        "un",
        "una",
        "uno",
        "unos",
        "y",
        "ya",
    ]
)


@dataclass
class Documento:
    id: str  # nombre del archivo sin .txt (p. ej. "Incidente_001")
    texto: str


@dataclass
class Fragmento:
    id: str  # "<documento>#<n>"
    doc_id: str
    seccion: str
    texto: str


def cargar_corpus(carpeta: Path) -> list[Documento]:
    if not carpeta.is_dir():
        sys.exit(f"ERROR: no existe la carpeta del corpus: {carpeta}")
    documentos = []
    for archivo in sorted(carpeta.glob("*.txt")):
        try:
            # utf-8-sig admite archivos con y sin BOM, que añaden algunos editores.
            texto = archivo.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            sys.exit(
                f"ERROR: {archivo.name} no esta guardado en UTF-8. "
                "Abrelo en VS Code y guardalo con codificacion UTF-8."
            )
        texto = texto.replace("\r\n", "\n").strip()
        if not texto:
            continue
        if "Ã" in texto:  # indicio de UTF-8 codificado dos veces ("Ã³" en lugar de "ó")
            print(f"AVISO: {archivo.name} parece tener tildes corruptas. Revisa su codificacion.")
        documentos.append(Documento(archivo.stem, texto))
    if not documentos:
        sys.exit(f"ERROR: no hay documentos .txt con contenido en {carpeta}")
    return documentos


def fragmentar(doc: Documento, estrategia: str) -> list[Fragmento]:
    if estrategia == "documento":
        return [Fragmento(f"{doc.id}#0", doc.id, "(documento completo)", doc.texto)]
    # "secciones": cada bloque separado por una línea en blanco es un fragmento. Se le
    # antepone el título del documento, sin el cual perdería su contexto.
    bloques = [b.strip() for b in re.split(r"\n\s*\n", doc.texto) if b.strip()]
    titulo = bloques[0].splitlines()[0].strip()
    fragmentos = []
    for i, bloque in enumerate(bloques):
        nombre = "encabezado" if i == 0 else bloque.splitlines()[0].strip()
        texto = bloque if i == 0 else f"{titulo}\n{bloque}"
        fragmentos.append(Fragmento(f"{doc.id}#{i}", doc.id, nombre, texto))
    return fragmentos


def cargar_consultas(ruta: Path, ids_validos: set[str]) -> list[dict]:
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        sys.exit(f"ERROR: no existe {ruta}")
    except json.JSONDecodeError as e:
        sys.exit(f"ERROR: {ruta.name} no es un JSON valido (linea {e.lineno}): {e.msg}")
    consultas = datos.get("consultas", [])
    errores, vistos = [], set()
    for c in consultas:
        cid = c.get("id", "?")
        for campo in ("id", "tipo", "consulta", "relevantes"):
            if campo not in c:
                errores.append(f"{cid}: falta el campo '{campo}'")
        if cid in vistos:
            errores.append(f"{cid}: id repetido")
        vistos.add(cid)
        desconocidos = set(c.get("relevantes", [])) - ids_validos
        if desconocidos:
            errores.append(f"{cid}: documentos que no existen en el corpus: {sorted(desconocidos)}")
    if errores:
        sys.exit(
            f"ERROR en {ruta.name}:\n  "
            + "\n  ".join(errores)
            + f"\nDocumentos validos: {sorted(ids_validos)}"
        )
    if not any(c["relevantes"] for c in consultas):
        sys.exit(f"ERROR: {ruta.name} no tiene consultas con documentos esperados.")
    return consultas


# Los dos embedders comparten interfaz (documentos() y consultas()) para que la evaluación
# los trate por igual.
class EmbedderLexico:
    """Línea base TF-IDF, basada únicamente en términos en común.

    Fija el mínimo exigible: un modelo que no la supere, sobre todo en las paráfrasis, no
    aporta comprensión semántica que justifique su coste.
    """

    def __init__(self) -> None:
        self.max_tokens = None
        self.t_carga = 0.0
        self.vocabulario: dict[str, int] = {}
        self.idf = np.zeros(0)

    @staticmethod
    def tokenizar(texto: str) -> list[str]:
        t = unicodedata.normalize("NFKD", texto.lower())
        t = "".join(ch for ch in t if not unicodedata.combining(ch))  # elimina los diacríticos
        return [w for w in re.findall(r"[a-z0-9_]+", t) if len(w) > 1 and w not in PALABRAS_VACIAS]

    def documentos(self, textos: list[str]) -> np.ndarray:
        # El vocabulario y los pesos idf se obtienen solo de los documentos indexados.
        tokens = [self.tokenizar(t) for t in textos]
        palabras = sorted({w for ts in tokens for w in ts})
        self.vocabulario = {w: i for i, w in enumerate(palabras)}
        df = np.zeros(len(palabras))
        for ts in tokens:
            for w in set(ts):
                df[self.vocabulario[w]] += 1
        self.idf = np.log((1 + len(textos)) / (1 + df)) + 1.0
        return self._vectorizar(tokens)

    def consultas(self, textos: list[str]) -> np.ndarray:
        return self._vectorizar([self.tokenizar(t) for t in textos])

    def _vectorizar(self, lista_tokens: list[list[str]]) -> np.ndarray:
        conteos = np.zeros((len(lista_tokens), len(self.vocabulario)), dtype=np.float32)
        for i, ts in enumerate(lista_tokens):
            for w in ts:
                j = self.vocabulario.get(w)  # los términos ajenos al corpus no puntúan
                if j is not None:
                    conteos[i, j] += 1.0
        tf = np.zeros_like(conteos)
        hay = conteos > 0
        tf[hay] = 1.0 + np.log(conteos[hay])
        m = tf * self.idf
        normas = np.linalg.norm(m, axis=1, keepdims=True)
        return m / np.where(normas == 0, 1.0, normas)

    def contar_tokens(self, texto: str) -> int | None:
        return None


class EmbedderST:
    """Modelo de sentence-transformers con los prefijos que requiera cada candidato."""

    def __init__(
        self, modelo: str, prefijo_consulta: str = "", prefijo_documento: str = ""
    ) -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as e:
            raise RuntimeError(
                "sentence-transformers no esta instalado. Ejecuta el script dentro "
                "de la imagen del backend (ver rag_eval/README.md)."
            ) from e
        try:  # silencia avisos de transformers (p. ej. textos más largos que la ventana)
            from transformers.utils import logging as hf_logging

            hf_logging.set_verbosity_error()
        except ImportError:
            print("aviso: no se pudo ajustar el nivel de avisos de transformers", file=sys.stderr)
        t0 = time.perf_counter()
        self.modelo = SentenceTransformer(modelo, device="cpu")
        self.t_carga = time.perf_counter() - t0
        self.max_tokens = self.modelo.max_seq_length
        self.prefijo_consulta = prefijo_consulta
        self.prefijo_documento = prefijo_documento

    def _codificar(self, textos: list[str]) -> np.ndarray:
        # prompt="" anula el prefijo por defecto del modelo, de modo que solo se aplican
        # los declarados en CANDIDATOS.
        return self.modelo.encode(
            list(textos),
            prompt="",
            batch_size=16,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )

    def documentos(self, textos: list[str]) -> np.ndarray:
        return self._codificar([self.prefijo_documento + t for t in textos])

    def consultas(self, textos: list[str]) -> np.ndarray:
        return self._codificar([self.prefijo_consulta + t for t in textos])

    def contar_tokens(self, texto: str) -> int | None:
        try:
            tok = self.modelo.tokenizer
            return len(
                tok(self.prefijo_documento + texto, add_special_tokens=True, truncation=False)[
                    "input_ids"
                ]
            )
        except Exception:
            return None


def crear_embedder(cfg: dict):
    if cfg["tipo"] == "lexico":
        return EmbedderLexico()
    return EmbedderST(
        cfg["modelo"], cfg.get("prefijo_consulta", ""), cfg.get("prefijo_documento", "")
    )


def evaluar(cliente, embedder, fragmentos: list[Fragmento], consultas: list[dict], nombre: str):
    """Indexa los fragmentos en una colección temporal y ejecuta cada consulta.

    Devuelve una fila de resultados por consulta y los tiempos medidos.
    """
    coleccion = cliente.create_collection(
        nombre,
        embedding_function=None,  # los vectores se calculan aquí, no en ChromaDB
        configuration={"hnsw": {"space": "cosine"}},  # distancia = 1 - similitud coseno
    )
    try:
        t0 = time.perf_counter()
        vectores = embedder.documentos([f.texto for f in fragmentos])
        t_indexado = time.perf_counter() - t0
        coleccion.add(
            ids=[f.id for f in fragmentos],
            embeddings=vectores.tolist(),
            metadatas=[{"doc": f.doc_id, "seccion": f.seccion} for f in fragmentos],
        )
        embedder.consultas(["calentamiento"])  # excluye de la medida el coste de la primera llamada
        filas, tiempos_ms = [], []
        for c in consultas:
            # Se mide consulta a consulta, el patrón de uso del agente.
            t0 = time.perf_counter()
            vq = embedder.consultas([c["consulta"]])
            r = coleccion.query(
                query_embeddings=vq.tolist(),
                n_results=len(fragmentos),
                include=["distances", "metadatas"],
            )
            tiempos_ms.append((time.perf_counter() - t0) * 1000)
            filas.append(puntuar(c, ranking_por_documento(r["metadatas"][0], r["distances"][0])))
    finally:
        cliente.delete_collection(nombre)
    return filas, {
        "t_indexado_s": round(t_indexado, 3),
        "ms_por_consulta": round(float(np.mean(tiempos_ms)), 1),
        "dimension": int(vectores.shape[1]),
    }


def ranking_por_documento(metadatas: list[dict], distancias: list[float]) -> list[dict]:
    """Convierte la lista de fragmentos en un ranking de documentos.

    Cada documento toma la similitud de su mejor fragmento.
    """
    ranking, vistos = [], set()
    for meta, dist in zip(metadatas, distancias, strict=True):
        if meta["doc"] in vistos:
            continue
        vistos.add(meta["doc"])
        ranking.append(
            {
                "doc": meta["doc"],
                "similitud": round(1.0 - float(dist), 4),
                "seccion": meta["seccion"],
            }
        )
    return ranking


def puntuar(consulta: dict, ranking: list[dict]) -> dict:
    relevantes = set(consulta["relevantes"])
    fila = {
        "id": consulta["id"],
        "tipo": consulta["tipo"],
        "relevantes": sorted(relevantes),
        "top1": ranking[0]["doc"],
        "seccion_top1": ranking[0]["seccion"],
        "similitud_top1": ranking[0]["similitud"],
        "ranking": ranking,
    }
    if relevantes:
        rango = next((i for i, r in enumerate(ranking, 1) if r["doc"] in relevantes), None)
        sim_rel = ranking[rango - 1]["similitud"] if rango else None
        sim_otro = next((r["similitud"] for r in ranking if r["doc"] not in relevantes), 0.0)
        fila.update(
            rango=rango,
            acierto=rango == 1,
            similitud_relevante=sim_rel,
            similitud_otro=sim_otro,
            margen=round(sim_rel - sim_otro, 4) if sim_rel is not None else None,
        )
    return fila


def resumir(filas: list[dict]) -> dict:
    pos = [f for f in filas if f["relevantes"]]
    neg = [f for f in filas if not f["relevantes"]]
    margenes = [f["margen"] for f in pos if f["margen"] is not None]
    por_tipo: dict[str, list[int]] = {}
    for f in pos:
        aciertos_total = por_tipo.setdefault(f["tipo"], [0, 0])
        aciertos_total[0] += int(f["acierto"])
        aciertos_total[1] += 1
    sims_acierto = [f["similitud_top1"] for f in pos if f["acierto"]]
    sim_min_acierto = min(sims_acierto) if sims_acierto else None
    sim_max_neg = max((f["similitud_top1"] for f in neg), default=None)
    separa = umbral = None
    if sim_min_acierto is not None and sim_max_neg is not None:
        separa = sim_max_neg < sim_min_acierto
        if separa:
            umbral = round((sim_min_acierto + sim_max_neg) / 2, 3)
    return {
        "hit1": round(float(np.mean([f["acierto"] for f in pos])), 3),
        "hit3": round(float(np.mean([f["rango"] is not None and f["rango"] <= 3 for f in pos])), 3),
        "mrr": round(float(np.mean([1 / f["rango"] if f["rango"] else 0.0 for f in pos])), 3),
        "margen_medio": round(float(np.mean(margenes)), 3) if margenes else None,
        "por_tipo": por_tipo,
        "sim_min_acierto": sim_min_acierto,
        "sim_max_sin_respuesta": sim_max_neg,
        "separa": separa,
        "umbral_sugerido": umbral,
    }


def diagnosticar_truncamiento(embedder, fragmentos: list[Fragmento]) -> dict:
    """Cuenta los fragmentos más largos que la ventana de tokens del modelo.

    Lo que queda fuera de la ventana no influye en el vector: el modelo no lo ve.
    """
    if embedder.max_tokens is None:
        return {"ventana": None, "truncados": None, "total": len(fragmentos), "max_tokens": None}
    tokens = [embedder.contar_tokens(f.texto) for f in fragmentos]
    if any(t is None for t in tokens):
        return {
            "ventana": embedder.max_tokens,
            "truncados": None,
            "total": len(fragmentos),
            "max_tokens": None,
        }
    return {
        "ventana": embedder.max_tokens,
        "truncados": sum(t > embedder.max_tokens for t in tokens),
        "total": len(fragmentos),
        "max_tokens": max(tokens),
    }


def version(paquete: str) -> str:
    try:
        return importlib.metadata.version(paquete)
    except importlib.metadata.PackageNotFoundError:
        return "no instalado"


def fmt(x, nd=2) -> str:
    return "-" if x is None else f"{x:.{nd}f}"


def texto_truncados(tr: dict) -> str:
    if tr["ventana"] is None:
        return "-"
    if tr["truncados"] is None:
        return "?"
    return f"{tr['truncados']}/{tr['total']}"


def clave_orden(comb: dict):
    r = comb["resumen"]
    return (r["hit1"], r["mrr"], r["margen_medio"] if r["margen_medio"] is not None else -1)


def imprimir_resumen(combinaciones: list[dict], n_pos: int, n_neg: int) -> dict:
    print(f"\nRESUMEN ({n_pos} consultas con respuesta, {n_neg} sin respuesta)")
    print(
        f"{'modelo':<13} {'estrategia':<10} {'Hit@1':>6} {'Hit@3':>6} {'MRR':>5} {'margen':>7} "
        f"{'trunc':>6} {'umbral':>7} {'ms/cons':>8}"
    )
    for c in combinaciones:
        r = c["resumen"]
        print(
            f"{c['clave']:<13} {c['estrategia']:<10} {r['hit1']:>6.2f} {r['hit3']:>6.2f} {r['mrr']:>5.2f} "
            f"{fmt(r['margen_medio'], 3):>7} {texto_truncados(c['truncamiento']):>6} "
            f"{fmt(r['umbral_sugerido'], 3):>7} {c['tiempos']['ms_por_consulta']:>8.1f}"
        )
    mejor = max(combinaciones, key=clave_orden)
    r = mejor["resumen"]
    print(
        f"\nMejor combinacion: {mejor['clave']} / {mejor['estrategia']} "
        f"(Hit@1 {r['hit1']:.2f}, MRR {r['mrr']:.2f}, margen {fmt(r['margen_medio'], 3)})"
    )
    fallos = [f for f in mejor["filas"] if f["relevantes"] and not f["acierto"]]
    for f in fallos:
        print(
            f"  Fallo {f['id']}: primero salio {f['top1']} (esperado {', '.join(f['relevantes'])})"
        )
    return mejor


def escribir_informe(carpeta: Path, ctx: dict) -> tuple[Path, Path]:
    carpeta.mkdir(parents=True, exist_ok=True)
    marca = ctx["fecha"].strftime("%Y%m%d_%H%M%S")
    ruta_json = carpeta / f"eval_{marca}.json"
    ruta_md = carpeta / f"eval_{marca}.md"

    datos_json = {k: v for k, v in ctx.items() if k not in ("fecha", "mejor")}
    datos_json["fecha"] = ctx["fecha"].isoformat(timespec="seconds")
    datos_json["mejor"] = f"{ctx['mejor']['clave']}/{ctx['mejor']['estrategia']}"
    ruta_json.write_text(json.dumps(datos_json, ensure_ascii=False, indent=2), encoding="utf-8")
    ruta_md.write_text(generar_markdown(ctx), encoding="utf-8")
    return ruta_md, ruta_json


def generar_markdown(ctx: dict) -> str:
    combs, consultas, mejor = ctx["combinaciones"], ctx["consultas"], ctx["mejor"]
    pos = [c for c in consultas if c["relevantes"]]
    neg = [c for c in consultas if not c["relevantes"]]
    orden = ["sensor", "administrador", "parafrasis"]
    tipos = [t for t in orden if any(c["tipo"] == t for c in pos)]
    tipos += sorted({c["tipo"] for c in pos} - set(orden))
    etiqueta = {f"{c['clave']}/{c['estrategia']}": c for c in combs}
    L = []
    a = L.append

    a("# Evaluación de embeddings — Centinela-IA\n")
    a(f"- **Fecha:** {ctx['fecha'].strftime('%Y-%m-%d %H:%M')}")
    a(
        f"- **Corpus:** {len(ctx['documentos'])} documentos de `backend/knowledge/`: "
        + ", ".join(f"`{d}`" for d in ctx["documentos"])
    )
    a(
        f"- **Consultas:** {len(pos)} con documento esperado y {len(neg)} sin respuesta (`rag_eval/consultas_eval.json`)"
    )
    a(
        "- **Búsqueda:** Chroma en memoria, distancia coseno, ranking completo por documento "
        "(cada documento toma la similitud de su mejor fragmento)"
    )
    v = ctx["versiones"]
    a(
        f"- **Entorno:** Python {v['python']} · chromadb {v['chromadb']} · sentence-transformers "
        f"{v['sentence-transformers']} · torch {v['torch']} · numpy {v['numpy']}\n"
    )

    a("## 1. Resumen\n")
    a(
        "| Modelo | Estrategia | Hit@1 | Hit@3 | MRR | Margen medio | Fragmentos truncados | ms/consulta |"
    )
    a("|---|---|---|---|---|---|---|---|")
    for c in combs:
        r = c["resumen"]
        nombre = f"**{c['clave']}**" if c is mejor else c["clave"]
        a(
            f"| {nombre} | {c['estrategia']} | {r['hit1']:.2f} | {r['hit3']:.2f} | {r['mrr']:.2f} | "
            f"{fmt(r['margen_medio'], 3)} | {texto_truncados(c['truncamiento'])} | {c['tiempos']['ms_por_consulta']:.1f} |"
        )
    r = mejor["resumen"]
    a(
        f"\n**Mejor combinación:** `{mejor['clave']}` con estrategia `{mejor['estrategia']}` "
        f"(Hit@1 {r['hit1']:.2f}, MRR {r['mrr']:.2f}). Criterio: Hit@1, luego MRR, luego margen.\n"
    )
    a(
        "> **Hit@1:** proporción de consultas cuyo primer resultado es un documento esperado. "
        "**MRR:** promedio de 1/posición del primer documento esperado (1,00 = siempre primero). "
        "**Margen:** similitud del mejor documento esperado menos la del mejor documento no esperado; "
        "positivo y alto = separación robusta. **Fragmentos truncados:** fragmentos más largos que la "
        "ventana de tokens del modelo; lo que queda fuera no influye en la búsqueda.\n"
    )

    a("### Modelos evaluados\n")
    a("| Clave | Modelo | Descripción |")
    a("|---|---|---|")
    for clave in ctx["modelos_pedidos"]:
        cfg = CANDIDATOS[clave]
        a(f"| `{clave}` | `{cfg['modelo']}` | {cfg['descripcion']} |")
    a("")

    a("## 2. Aciertos por tipo de consulta\n")
    a("| Modelo | Estrategia | " + " | ".join(tipos) + " |")
    a("|---|---|" + "---|" * len(tipos))
    for c in combs:
        celdas = []
        for t in tipos:
            ac, tot = c["resumen"]["por_tipo"].get(t, [0, 0])
            celdas.append(f"{ac}/{tot}")
        a(f"| {c['clave']} | {c['estrategia']} | " + " | ".join(celdas) + " |")
    a("")

    a("## 3. Posición del documento esperado, por consulta\n")
    a(
        "1 = acierto. En las consultas sin respuesta se muestra la similitud del primer resultado "
        "(cuanto más baja, mejor).\n"
    )
    cols = list(etiqueta)
    a("| Consulta | Tipo | Esperado | " + " | ".join(f"`{k}`" for k in cols) + " |")
    a("|---|---|---|" + "---|" * len(cols))
    for q in consultas:
        celdas = []
        for k in cols:
            f = next(x for x in etiqueta[k]["filas"] if x["id"] == q["id"])
            if q["relevantes"]:
                celdas.append("1" if f["acierto"] else f"**{f['rango'] or '-'}**")
            else:
                celdas.append(f"{f['similitud_top1']:.2f}")
        esperado = ", ".join(q["relevantes"]) or "—"
        a(f"| {q['id']} | {q['tipo']} | {esperado} | " + " | ".join(celdas) + " |")
    a("")

    a("## 4. Truncamiento\n")
    con_ventana = [c for c in combs if c["truncamiento"]["ventana"] is not None]
    if con_ventana:
        a(
            "| Modelo | Ventana (tokens) | Estrategia | Fragmentos truncados | Fragmento más largo (tokens) |"
        )
        a("|---|---|---|---|---|")
        for c in con_ventana:
            tr = c["truncamiento"]
            a(
                f"| {c['clave']} | {tr['ventana']} | {c['estrategia']} | {texto_truncados(tr)} | {tr['max_tokens'] or '?'} |"
            )
    else:
        a("Ningún modelo evaluado tiene ventana de tokens (la línea base léxica no trunca).")
    a("")

    a("## 5. Umbral de similitud para descartar contexto irrelevante\n")
    a(
        "| Modelo | Estrategia | Menor similitud de un acierto | Mayor similitud sin respuesta | ¿Separa? | Umbral sugerido |"
    )
    a("|---|---|---|---|---|---|")
    for c in combs:
        r = c["resumen"]
        separa = "-" if r["separa"] is None else ("sí" if r["separa"] else "no")
        a(
            f"| {c['clave']} | {c['estrategia']} | {fmt(r['sim_min_acierto'], 3)} | "
            f"{fmt(r['sim_max_sin_respuesta'], 3)} | {separa} | {fmt(r['umbral_sugerido'], 3)} |"
        )
    a(
        f"\nCon solo {len(neg)} consultas sin respuesta, el umbral es orientativo: conviene validarlo "
        "con más consultas fuera de tema antes de fijarlo en el sistema.\n"
    )

    a(f"## 6. Detalle de la mejor combinación (`{mejor['clave']}` / `{mejor['estrategia']}`)\n")
    a(
        "| Consulta | Esperado | Primer resultado | Sección del mejor fragmento | Similitud | Margen | Acierto |"
    )
    a("|---|---|---|---|---|---|---|")
    for f in mejor["filas"]:
        esperado = ", ".join(f["relevantes"]) or "—"
        acierto = "-" if not f["relevantes"] else ("sí" if f["acierto"] else "**no**")
        a(
            f"| {f['id']} | {esperado} | {f['top1']} | {f['seccion_top1']} | {f['similitud_top1']:.3f} | "
            f"{fmt(f.get('margen'), 3)} | {acierto} |"
        )
    a("")

    if ctx["errores_modelo"]:
        a("## Modelos no evaluados\n")
        for clave, err in ctx["errores_modelo"].items():
            a(f"- `{clave}`: {err}")
        a("")

    a("## Limitaciones\n")
    a(
        f"- Conjunto pequeño ({len(pos)} consultas con respuesta, {len(ctx['documentos'])} documentos): "
        "una sola consulta mueve Hit@1 en "
        f"{1 / len(pos):.2f}. Los resultados orientan la elección, no la demuestran estadísticamente."
    )
    a(
        "- La evaluación es por documento. Con la estrategia por secciones, el agente recibirá fragmentos: "
        "revisa en la tabla 6 si la sección que salió primero es la que responde la pregunta "
        "(por ejemplo, A3 debería traer la sección de límites de la política)."
    )
    a(
        "- Las consultas las redactó el equipo que conoce el corpus; pueden ser más fáciles que las reales."
    )
    a("- Los tiempos son de CPU en la máquina donde se ejecutó y sin GPU.\n")

    a("## Anexo: consultas evaluadas\n")
    a("| Id | Tipo | Consulta | Esperado | Nota |")
    a("|---|---|---|---|---|")
    for q in consultas:
        texto = q["consulta"].replace("|", "\\|")
        a(
            f"| {q['id']} | {q['tipo']} | {texto} | {', '.join(q['relevantes']) or '—'} | {q.get('nota', '')} |"
        )
    a("")
    return "\n".join(L)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Compara modelos de embeddings para el RAG de Centinela-IA."
    )
    p.add_argument(
        "--modelos",
        nargs="+",
        choices=list(CANDIDATOS),
        default=list(CANDIDATOS),
        help="modelos a comparar (por defecto, todos)",
    )
    p.add_argument(
        "--estrategias",
        nargs="+",
        choices=ESTRATEGIAS,
        default=list(ESTRATEGIAS),
        help="estrategias de fragmentacion (por defecto, ambas)",
    )
    p.add_argument("--corpus", type=Path, default=DIR_BACKEND / "knowledge")
    p.add_argument("--consultas", type=Path, default=DIR_SCRIPT / "consultas_eval.json")
    p.add_argument("--salida", type=Path, default=DIR_SCRIPT / "resultados")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    documentos = cargar_corpus(args.corpus)
    consultas = cargar_consultas(args.consultas, {d.id for d in documentos})
    fragmentos = {e: [f for d in documentos for f in fragmentar(d, e)] for e in args.estrategias}
    n_pos = sum(1 for c in consultas if c["relevantes"])
    n_neg = len(consultas) - n_pos

    print(
        f"Corpus: {len(documentos)} documentos -> "
        + ", ".join(f"{len(v)} fragmentos ({k})" for k, v in fragmentos.items())
    )
    print(f"Consultas: {n_pos} con respuesta, {n_neg} sin respuesta")

    cliente = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
    combinaciones, errores_modelo = [], {}
    for clave in args.modelos:
        cfg = CANDIDATOS[clave]
        print(f"\n[{clave}] cargando {cfg['modelo']} ...")
        try:
            embedder = crear_embedder(cfg)
        except Exception as e:  # un candidato que no carga no invalida el resto de la comparación
            errores_modelo[clave] = f"{type(e).__name__}: {str(e).splitlines()[0][:200]}"
            print(f"  NO SE PUDO CARGAR -> {errores_modelo[clave]}")
            continue
        if embedder.t_carga:
            print(f"  cargado en {embedder.t_carga:.1f} s (ventana: {embedder.max_tokens} tokens)")
        for estrategia in args.estrategias:
            frags = fragmentos[estrategia]
            filas, tiempos = evaluar(
                cliente, embedder, frags, consultas, f"eval-{clave}-{estrategia}"
            )
            resumen = resumir(filas)
            truncamiento = diagnosticar_truncamiento(embedder, frags)
            combinaciones.append(
                {
                    "clave": clave,
                    "modelo": cfg["modelo"],
                    "estrategia": estrategia,
                    "resumen": resumen,
                    "truncamiento": truncamiento,
                    "tiempos": {**tiempos, "t_carga_s": round(embedder.t_carga, 2)},
                    "filas": filas,
                }
            )
            print(
                f"  {estrategia:<10} Hit@1 {resumen['hit1']:.2f}  MRR {resumen['mrr']:.2f}  "
                f"truncados {texto_truncados(truncamiento)}"
            )
        del embedder  # libera la memoria antes de cargar el siguiente modelo

    if not combinaciones:
        sys.exit(
            "\nNingun modelo pudo evaluarse. Revisa la conexion a internet (primera descarga)."
        )

    mejor = imprimir_resumen(combinaciones, n_pos, n_neg)
    ctx = {
        "fecha": datetime.now(),
        "documentos": [d.id for d in documentos],
        "consultas": consultas,
        "modelos_pedidos": [m for m in args.modelos if m not in errores_modelo],
        "versiones": {
            "python": platform.python_version(),
            "chromadb": version("chromadb"),
            "sentence-transformers": version("sentence-transformers"),
            "torch": version("torch"),
            "numpy": version("numpy"),
        },
        "combinaciones": combinaciones,
        "mejor": mejor,
        "errores_modelo": errores_modelo,
    }
    ruta_md, ruta_json = escribir_informe(args.salida, ctx)
    print(
        f"\nInforme: {ruta_md.relative_to(DIR_BACKEND) if ruta_md.is_relative_to(DIR_BACKEND) else ruta_md}"
    )
    print(f"Datos:   {ruta_json.name}")


if __name__ == "__main__":
    main()
