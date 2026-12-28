# Base de conocimiento (RAG)

Responde a una pregunta: *¿esto ya pasó antes en esta red y qué se hizo?* Busca incidentes y políticas
internas parecidos a la alerta y entrega los documentos al agente.

## Cómo funciona

```mermaid
flowchart LR
  Q[Consulta] --> S[Búsqueda semántica<br/>Chroma]
  Q --> L[Búsqueda léxica<br/>TF-IDF]
  S --> F[Fusión de los<br/>dos órdenes]
  L --> F
  F --> T[Tres primeros] --> U{Similitud ≥ 0,36} --> D[Documentos completos]
```

- Se **indexan secciones** y se **entregan documentos completos**: una sección corta se encuentra
  mejor, pero el agente necesita todo el contexto.
- La búsqueda semántica reconoce frases distintas con el mismo significado; la léxica, términos exactos
  como `SYN` o `nmap`.
- Si ningún documento alcanza el umbral, el agente recibe que no hay precedentes.

El índice se reconstruye solo cuando cambian los documentos, el modelo o la forma de dividirlos.

Los motivos de cada elección están en el [ADR 5](../../../docs/adr/0005-busqueda-hibrida.md) y los
resultados, en la [evaluación](../../../docs/evaluacion.md#encuentra-el-rag-el-documento-correcto).

## Uso

| Ruta | Uso |
|---|---|
| `POST /rag/query` | Busca por texto. Devuelve los documentos aceptados y los descartados, con su similitud |
| `GET /rag/status` | Modelo, documentos indexados y secciones que superan la ventana del modelo |
| `/knowledge/documents` | Consultar, crear, editar y eliminar documentos. Modificar exige ser administrador |

La referencia completa está en http://localhost:8000/docs.

**Añadir un documento.** Desde el panel, en *Conocimiento*. La primera línea es el título y las
secciones se separan con una línea en blanco. Los archivos de `backend/knowledge/` solo se cargan la
primera vez, al crear el volumen. Conviene añadir también una consulta que lo tenga como respuesta en
`backend/rag_eval/consultas_eval.json`.

Si el RAG no puede iniciarse, el backend sigue funcionando, `/rag/*` responde `503` con la causa y
el agente analiza sin contexto.

## Límites

- **No es un control de seguridad.** Los equipos protegidos se definen en el inventario y la política,
  no en estos documentos.
- El umbral se calibró con solo dos consultas fuera de tema.
- Las cifras se distinguen mal: 18 y 130 puertos se parecen para el modelo. Valorarlas corresponde al
  detector.

## Pruebas

```bash
./scripts/test-backend.sh 26_centinela-backend tests.test_rag tests.test_knowledge_admin
```

La calidad de la búsqueda se comprueba con el modelo real, según se indica en
[`backend/rag_eval`](../../rag_eval/README.md).
