# 5. Búsqueda híbrida en la base de conocimiento

**Estado:** aceptada (octubre de 2026). El umbral es provisional.

## Contexto

El agente necesita encontrar incidentes y políticas parecidos a la alerta. Los textos están en
español y mezclan lenguaje corriente con términos exactos, como `SYN` o `nmap`.

## Decisión

- Cada documento se indexa por secciones, y al agente se le entregan completos los tres mejores.
- Se combinan una búsqueda semántica (`paraphrase-multilingual-MiniLM-L12-v2`) y una léxica
  (TF-IDF) mediante Reciprocal Rank Fusion, que ordena por posición y no exige comparar escalas.
- Se descartan los documentos con una similitud semántica menor de 0,36.

## Alternativas

| Opción | Hit@1 | Hit@3 |
|---|---|---|
| Modelo por defecto de Chroma, en inglés | 0,25 | 0,83 |
| Solo léxica | 0,58 | 1,00 |
| Solo semántica multilingüe | 0,58 | 1,00 |
| **Híbrida** | **0,67** | **1,00** |

Otras combinaciones obtuvieron hasta 0,75, pero no se habían planteado antes de ver los datos:
elegir la mejor entre muchas infla el resultado.

## Consecuencias

- El documento correcto apareció siempre entre los tres primeros, que son los que recibe el agente.
- Con 12 consultas y 5 documentos, la ventaja sobre la búsqueda léxica **no es significativa**.
- El umbral se fijó con solo dos consultas fuera de tema: debe revisarse al ampliar los documentos.
- Cambiar de modelo obliga a reconstruir el índice. Se hace solo, al detectar que la huella del
  modelo o de los documentos ha cambiado.
