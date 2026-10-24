# Base de conocimiento (RAG)

Recupera incidentes previos y políticas internas para que el agente pueda
responder *"¿esto ya pasó antes en esta red y qué se hizo?"* con respaldo
documental.

## Cómo funciona

```
consulta ──┬─► modelo multilingüe ─► Chroma (coseno) ──► similitud por documento ─┐
           │                                                                       ├─► RRF ─► top 3 ─► umbral ─► documentos completos
           └─► TF-IDF ─────────────────────────────────► similitud por documento ─┘
```

1. El corpus (`backend/knowledge/*.txt`) se divide en **secciones**: cada bloque
   separado por una línea en blanco, con el título del documento antepuesto.
2. Cada consulta se busca en dos índices sobre esas secciones: el **semántico**
   (Chroma con el modelo multilingüe) y el **léxico** (TF-IDF). Cada documento
   toma la similitud de su mejor sección.
3. Los dos rankings se fusionan con **Reciprocal Rank Fusion** (`fusion.py`).
4. El agente recibe los **3 documentos completos** mejor ubicados: se busca por
   secciones pequeñas, pero se entrega el incidente o la política entera.
5. Se descartan los documentos cuya similitud semántica no llega al **umbral**.

Al arrancar, el backend calcula una **huella** del modelo, la fragmentación y el
corpus. Si coincide con la del índice guardado lo reutiliza; si no, lo
reconstruye. Así nunca se consulta un índice construido con otro modelo, un
error que Chroma no detecta por sí solo.

## Decisiones y evidencia

Todas salen de la evaluación de `backend/rag_eval/` (informes en `rag_eval/resultados/`).

| Decisión | Valor | Por qué |
|---|---|---|
| Modelo | `paraphrase-multilingual-MiniLM-L12-v2` | El modelo por defecto de Chroma, en inglés, rindió **por debajo** de la línea base léxica (Hit@1 0,42 frente a 0,58) y no permite umbral |
| Fragmentación | por secciones | Con el documento completo, la ventana de 128 tokens dejaba ver solo una parte de cada documento: Hit@1 sube de 0,33 a 0,58 al fragmentar |
| Búsqueda | híbrida TF-IDF + semántica, RRF k = 60 | Hit@1 0,67, Hit@3 1,00, MRR 0,83; mismo resultado con dos métodos de fusión |
| Contexto | 3 documentos completos | Hit@3 = 1,00: el documento correcto siempre está entre los tres primeros. Entregar el documento completo cubre los casos en que la búsqueda acierta el documento pero no la sección (consulta A6) |
| Umbral | 0,36 (provisional) | Los aciertos tienen similitud ≥ 0,42 y las consultas fuera de tema ≤ 0,31. Solo hay 2 consultas negativas: conviene validarlo con más |

## API

`POST /rag/query`

```json
{ "text": "El host 172.18.0.7 contactó 130 puertos distintos ...", "top_k": 3 }
```

Respuesta (abreviada):

```json
{
  "relevant": true,
  "threshold": 0.36,
  "results": [
    {
      "doc_id": "Incidente_001", "kind": "incidente", "rank": 1,
      "semantic_similarity": 0.83, "lexical_similarity": 0.61,
      "semantic_section": "DESCRIPCIÓN", "lexical_section": "DESCRIPCIÓN",
      "text": "INCIDENTE Incidente_001\nFecha: ..."
    }
  ],
  "discarded": [],
  "elapsed_ms": 18.2
}
```

- `results`: documentos que superan el umbral; es lo que recibe el agente.
- `discarded`: documentos del top que no llegaron al umbral (para transparencia).
- `relevant: false` significa que no hay precedentes: el agente no debe inventarlos.

`GET /rag/status` devuelve el modelo, los documentos, la huella del índice, si se
reconstruyó al arrancar y las secciones que superan la ventana del modelo.

Si el RAG no puede iniciar (por ejemplo, falta el modelo), el backend sigue
funcionando: `/health` responde normal y `/rag/*` devuelve 503 con la causa.

## Configuración

| Variable | Por defecto |
|---|---|
| `RAG_MODEL` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (también en el `Dockerfile`) |
| `RAG_KNOWLEDGE_DIR` | `backend/knowledge` |
| `RAG_CHROMA_DIR` | `backend/chroma_data` (en Docker, el volumen `chroma-data`) |
| `RAG_TOP_K` | 3 |
| `RAG_RRF_K` | 60 |
| `RAG_THRESHOLD` | 0.36 |

## Agregar conocimiento

1. Crear un `.txt` en `backend/knowledge/`, guardado en **UTF-8**: título en la
   primera línea y secciones separadas por una línea en blanco, cada una con su
   nombre en la primera línea (ver los incidentes existentes).
2. Mantener cada sección corta: la ventana del modelo es de 128 tokens y la
   sección más larga actual mide 125. `GET /rag/status` lista en
   `fragments_over_window` las que se pasan; esas hay que dividirlas.
3. Reconstruir el backend: `docker compose up -d --build backend`. El índice se
   reconstruye solo al detectar el cambio.
4. Agregar a `rag_eval/consultas_eval.json` consultas que tengan el documento
   nuevo como respuesta, y correr la evaluación de regresión.

## Verificar

Desde la raíz del repositorio, en PowerShell:

```powershell
# Pruebas unitarias (embeddings simulados, segundos)
docker run --rm -v "${PWD}\backend:/work" -w /work centinela-backend python -m unittest discover -s tests -v

# Evaluación de regresión con el modelo real y las consultas de rag_eval/
docker run --rm -v "${PWD}\backend:/work" -w /work centinela-backend python -m app.rag.evaluate
```

Con el corpus y las consultas actuales, la evaluación debe dar **Hit@1 0.67,
Hit@3 1.00 y MRR 0.83**: el mismo resultado que la evaluación de modelos. Si
algún cambio baja la calidad de los mínimos, termina con `REGRESION`.

## Limitaciones

- El umbral es provisional: se calibró con solo dos consultas fuera de tema.
- El RAG **no es un control de seguridad**. La lista de hosts protegidos debe
  vivir en la configuración del motor de políticas, no depender de que la
  búsqueda la encuentre.
- Los embeddings distinguen mal las magnitudes (18 frente a 130 puertos): eso le
  corresponde al detector. El RAG trae ambos precedentes entre los tres primeros.
- Corpus pequeño (5 documentos): los resultados orientan, no demuestran.
