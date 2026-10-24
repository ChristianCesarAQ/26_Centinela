# rag_eval — Evaluación del RAG

Herramientas para elegir el modelo de embeddings y la forma de fragmentar el
corpus **antes** de construir el RAG del backend (tareas 3 y 4).

> Las decisiones que salieron de esta evaluación ya están implementadas en
> `backend/app/rag/` (ver su README). Para comprobar el RAG **de producción**
> con estas mismas consultas, usa `python -m app.rag.evaluate`.

| Archivo | Qué es |
|---|---|
| `consultas_eval.json` | Conjunto de evaluación: cada consulta con el documento que debería recuperar |
| `comparar_embeddings.py` | Indexa `backend/knowledge/` en Chroma con cada modelo y mide los aciertos |
| `fusionar_resultados.py` | Evalúa la búsqueda híbrida (léxica + semántica) a partir del JSON anterior |
| `resultados/` | Informes generados (Markdown + JSON). Se crea al ejecutar |

## Cómo ejecutarlo

Se ejecuta dentro de la imagen del backend, que ya trae chromadb,
sentence-transformers y PyTorch. No hace falta instalar Python en Windows.

En **PowerShell**, desde la raíz del repositorio:

```powershell
docker compose build backend
docker run --rm -v "${PWD}\backend:/work" -v centinela-modelos:/root/.cache -w /work centinela-backend python rag_eval/comparar_embeddings.py
```

- `-v "${PWD}\backend:/work"` monta la carpeta `backend`: el script lee el
  corpus de tu disco y deja el informe en `backend/rag_eval/resultados/`.
- `-v centinela-modelos:/root/.cache` guarda los modelos en un volumen de
  Docker. La primera ejecución descarga alrededor de 1 GB; las siguientes no
  descargan nada.
- Si Docker no encuentra la imagen, busca su nombre con `docker images`
  (es `<carpeta-del-proyecto>-backend`).
- En **cmd.exe**, cambia `${PWD}` por `%cd%`.

Opciones útiles (se agregan al final del comando):

```text
--modelos lexico                  prueba rápida, no descarga nada
--modelos lexico minilm-multi     solo algunos modelos
--estrategias secciones           una sola estrategia de fragmentación
```

### Búsqueda híbrida

`fusionar_resultados.py` toma el JSON que generó `comparar_embeddings.py` y
fusiona los rankings léxico y semántico, sin volver a ejecutar los modelos.
Solo usa la biblioteca estándar, así que funciona dentro o fuera de Docker:

```powershell
docker run --rm -v "${PWD}\backend:/work" -w /work centinela-backend python rag_eval/fusionar_resultados.py rag_eval/resultados/eval_AAAAMMDD_HHMMSS.json
```

Genera `eval_AAAAMMDD_HHMMSS_hibrido_secciones.md` junto al JSON (con
`--estrategia documento`, el de documento completo). Usa dos métodos de fusión:
RRF con k = 60, que es el estándar, y CombSUM sobre similitudes normalizadas.
Distingue las combinaciones **planteadas** antes de ver los datos de las
**exploratorias**.

## Qué compara

**Modelos** (`--modelos`):

| Clave | Modelo | Nota |
|---|---|---|
| `lexico` | TF-IDF en numpy | Línea base: solo coincidencia de palabras. Un modelo que no la supera no aporta comprensión |
| `minilm-en` | `sentence-transformers/all-MiniLM-L6-v2` | Inglés. Es el que Chroma usa por defecto, o sea, el de `prueba_chroma.py` |
| `minilm-multi` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | Multilingüe, entrenado para paráfrasis |
| `e5-multi` | `intfloat/multilingual-e5-small` | Multilingüe, entrenado para búsqueda; usa prefijos `query:` / `passage:` |

**Estrategias** (`--estrategias`):

- `documento`: cada archivo es un solo fragmento.
- `secciones`: un fragmento por bloque separado por una línea en blanco, con el
  título del documento antepuesto para no perder el contexto.

La búsqueda usa Chroma en memoria con distancia **coseno**. No toca
`chroma_data/`.

## Cómo leer el informe

| Métrica | Significado |
|---|---|
| **Hit@1** | Proporción de consultas cuyo primer resultado es un documento esperado |
| **MRR** | Promedio de 1/posición del primer documento esperado. 1,00 = siempre primero |
| **Margen** | Similitud del documento esperado menos la del mejor documento equivocado. Positivo y alto = separación robusta |
| **Truncados** | Fragmentos más largos que la ventana de tokens del modelo. **Lo que queda fuera de la ventana el modelo no lo ve** |
| **Umbral sugerido** | Similitud mínima para aceptar un resultado como contexto, calculada con las consultas sin respuesta |

## Cómo agregar consultas

Edita `consultas_eval.json` y agrega un objeto a la lista `consultas`:

```json
{
  "id": "S5",
  "tipo": "sensor",
  "consulta": "Texto de la consulta",
  "relevantes": ["Incidente_001"],
  "nota": "Por qué esta consulta es interesante"
}
```

- `relevantes`: nombres de archivo de `backend/knowledge/` **sin** `.txt`.
  Si escribes uno que no existe, el script lo avisa y no se ejecuta.
- Lista vacía (`[]`) = consulta sin respuesta en el corpus: sirve para
  calibrar el umbral.
- `tipo`: `sensor` (como la generará el sensor), `administrador` (pregunta en
  lenguaje natural), `parafrasis` (sin el vocabulario de los documentos) o
  `sin_respuesta`.
- **No copies frases de los documentos**: se mide comprensión, no coincidencia
  de texto.

Al agregar documentos nuevos al corpus, agrega también consultas que los
tengan como respuesta.

## Advertencia: cambiar de modelo obliga a reindexar

Los tres modelos producen vectores de 384 dimensiones. Si el índice se construye
con un modelo y se consulta con otro, Chroma **no da error**: devuelve
resultados sin sentido. Cuando el equipo elija el modelo, el índice de
`chroma_data/` debe regenerarse desde cero con ese modelo.
