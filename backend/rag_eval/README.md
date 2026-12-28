# Evaluación de la base de conocimiento

Consultas etiquetadas con las que se eligieron el modelo de embeddings, la división de los documentos
y la fusión, y con las que se comprueba que un cambio no empeora la búsqueda.

| Archivo | Contenido |
|---|---|
| `consultas_eval.json` | Cada consulta con los documentos que debería recuperar |
| `comparar_embeddings.py` | Compara modelos y formas de dividir los documentos |
| `fusionar_resultados.py` | Compara formas de combinar la búsqueda léxica y la semántica |
| `resultados/` | Informes con los que se tomó la decisión |

## Comprobar la búsqueda en uso

Con el código y los documentos del repositorio, sin red:

```bash
docker run --rm --network none \
  -v "$PWD/backend/app:/app/app:ro" -v "$PWD/backend/knowledge:/app/knowledge:ro" \
  -v "$PWD/backend/rag_eval:/app/rag_eval:ro" \
  26_centinela-backend python -m app.rag.evaluate
```

Debe dar Hit@1 0,67, Hit@3 1,00 y MRR 0,83. Termina con error si Hit@1 baja de 0,66 o Hit@3 de 1.

## Repetir la comparación

La primera vez descarga alrededor de 1 GB en modelos, que se conservan en un volumen.

```bash
docker run --rm -v "$PWD/backend:/work" -v centinela-modelos:/root/.cache -w /work \
  26_centinela-backend python rag_eval/comparar_embeddings.py

docker run --rm -v "$PWD/backend:/work" -w /work \
  26_centinela-backend python rag_eval/fusionar_resultados.py rag_eval/resultados/eval_AAAAMMDD_HHMMSS.json
```

`--modelos lexico` hace una prueba rápida sin descargas. Los demás modelos son `minilm-en` (el que usa
Chroma por defecto), `minilm-multi` (el elegido) y `e5-multi`.

## Métricas

| Métrica | Significado |
|---|---|
| Hit@1, Hit@3 | Proporción de consultas con un documento esperado en primer lugar o entre los tres primeros |
| MRR | Media de 1/posición del primer documento esperado; 1 significa siempre el primero |
| Margen | Similitud del documento esperado menos la del mejor equivocado |
| Truncados | Secciones más largas que la ventana del modelo, que ignora el resto |

## Añadir consultas

```json
{
  "id": "S5",
  "tipo": "sensor",
  "consulta": "Texto de la consulta",
  "relevantes": ["Incidente_001"],
  "nota": "Por qué interesa esta consulta"
}
```

- `relevantes` contiene nombres de `backend/knowledge/` sin `.txt`. Vacío indica que no hay respuesta, y
  sirve para calibrar el umbral.
- `tipo` puede ser `sensor`, `administrador`, `parafrasis` o `sin_respuesta`.
- No conviene copiar frases de los documentos: se mide la comprensión, no la coincidencia de texto.
