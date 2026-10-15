# Búsqueda híbrida — Centinela-IA (secciones)

- **Fuente:** `eval_20261014_035241.json` (mismas consultas y rankings que el informe de modelos)
- **Métodos:** RRF con k = 60 (empates resueltos por CombSUM) y CombSUM con normalización mín-máx por consulta
- **Consultas con respuesta:** 12

## 1. Resultados

| Sistema | Tipo | Método | Hit@1 | Hit@3 | MRR | sensor | administrador | parafrasis | Empates resueltos |
|---|---|---|---|---|---|---|---|---|---|
| lexico | individual | — | 0.58 | 1.00 | 0.76 | 3/4 | 4/6 | 0/2 | — |
| minilm-en | individual | — | 0.25 | 0.83 | 0.55 | 1/4 | 2/6 | 0/2 | — |
| minilm-multi | individual | — | 0.58 | 1.00 | 0.78 | 2/4 | 4/6 | 1/2 | — |
| e5-multi | individual | — | 0.58 | 1.00 | 0.76 | 3/4 | 3/6 | 1/2 | — |
| lexico+minilm-multi | planteada | RRF | 0.67 | 1.00 | 0.83 | 3/4 | 5/6 | 0/2 | 2 |
| lexico+minilm-multi | planteada | COMBSUM | 0.67 | 1.00 | 0.83 | 3/4 | 5/6 | 0/2 | — |
| lexico+e5-multi | planteada | RRF | 0.58 | 0.92 | 0.77 | 2/4 | 4/6 | 1/2 | 3 |
| lexico+e5-multi | planteada | COMBSUM | 0.67 | 0.92 | 0.81 | 3/4 | 4/6 | 1/2 | — |
| minilm-multi+e5-multi | exploratoria | RRF | 0.67 | 1.00 | 0.83 | 2/4 | 5/6 | 1/2 | 4 |
| minilm-multi+e5-multi | exploratoria | COMBSUM | 0.75 | 1.00 | 0.86 | 3/4 | 5/6 | 1/2 | — |
| lexico+minilm-multi+e5-multi | exploratoria | RRF | 0.75 | 1.00 | 0.88 | 3/4 | 5/6 | 1/2 | 0 |
| lexico+minilm-multi+e5-multi | exploratoria | COMBSUM | 0.75 | 1.00 | 0.86 | 3/4 | 5/6 | 1/2 | — |

> **Planteada:** combinación definida antes de ver los resultados. **Exploratoria:** se reporta, pero elegir la mejor entre varias combinaciones infla su resultado. **Empates resueltos:** consultas en que RRF dejó empatado el primer puesto y decidió CombSUM.

## 2. Comparación consulta a consulta

Consultas que la fusión acierta y el sistema individual no (**gana**), y al revés (**pierde**). El valor p es el de la prueba exacta de McNemar (bilateral).

| Fusión | Método | Frente a | Gana | Pierde | p |
|---|---|---|---|---|---|
| lexico+minilm-multi | RRF | lexico | 1 | 0 | 1.00 |
| lexico+minilm-multi | RRF | minilm-multi | 2 | 1 | 1.00 |
| lexico+minilm-multi | COMBSUM | lexico | 1 | 0 | 1.00 |
| lexico+minilm-multi | COMBSUM | minilm-multi | 2 | 1 | 1.00 |
| lexico+e5-multi | RRF | lexico | 2 | 2 | 1.00 |
| lexico+e5-multi | RRF | e5-multi | 1 | 1 | 1.00 |
| lexico+e5-multi | COMBSUM | lexico | 2 | 1 | 1.00 |
| lexico+e5-multi | COMBSUM | e5-multi | 2 | 1 | 1.00 |
| minilm-multi+e5-multi | RRF | minilm-multi | 3 | 2 | 1.00 |
| minilm-multi+e5-multi | RRF | e5-multi | 2 | 1 | 1.00 |
| minilm-multi+e5-multi | COMBSUM | minilm-multi | 3 | 1 | 0.62 |
| minilm-multi+e5-multi | COMBSUM | e5-multi | 3 | 1 | 0.62 |
| lexico+minilm-multi+e5-multi | RRF | lexico | 2 | 0 | 0.50 |
| lexico+minilm-multi+e5-multi | RRF | minilm-multi | 3 | 1 | 0.62 |
| lexico+minilm-multi+e5-multi | RRF | e5-multi | 3 | 1 | 0.62 |
| lexico+minilm-multi+e5-multi | COMBSUM | lexico | 2 | 0 | 0.50 |
| lexico+minilm-multi+e5-multi | COMBSUM | minilm-multi | 3 | 1 | 0.62 |
| lexico+minilm-multi+e5-multi | COMBSUM | e5-multi | 3 | 1 | 0.62 |

Con 12 consultas, diferencias de este tamaño no son estadísticamente significativas: para llegar a p < 0,05 la fusión tendría que, por ejemplo, ganar 6 consultas sin perder ninguna. Los resultados indican una dirección, no la demuestran.

## 3. Posición del documento esperado

| Consulta | Esperado | `lexico` | `minilm-en` | `minilm-multi` | `e5-multi` | `lexico+minilm-multi (RRF)` | `lexico+minilm-multi (COMBSUM)` | `lexico+e5-multi (RRF)` | `lexico+e5-multi (COMBSUM)` |
|---|---|---|---|---|---|---|---|---|---|
| S1 | Incidente_001 | 1 | **2** | 1 | 1 | 1 | 1 | 1 | 1 |
| S2 | Incidente_002 | 1 | **2** | 1 | **3** | 1 | 1 | **2** | 1 |
| S3 | Incidente_003 | **2** | **2** | **3** | 1 | **2** | **2** | **2** | **2** |
| S4 | Incidente_004, politica_contencion | 1 | 1 | **2** | 1 | 1 | 1 | 1 | 1 |
| A1 | Incidente_004, politica_contencion | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| A2 | politica_contencion | **2** | **3** | 1 | **2** | 1 | 1 | **2** | **2** |
| A3 | politica_contencion | 1 | **2** | 1 | **2** | 1 | 1 | **2** | **2** |
| A4 | Incidente_002 | **2** | **5** | **2** | 1 | **2** | **2** | 1 | 1 |
| A5 | Incidente_003 | 1 | 1 | **2** | 1 | 1 | 1 | 1 | 1 |
| A6 | politica_contencion, Incidente_004 | 1 | **2** | 1 | **2** | 1 | 1 | 1 | 1 |
| R1 | Incidente_001 | **3** | **3** | **2** | **3** | **2** | **2** | **4** | **4** |
| R2 | Incidente_002 | **3** | **5** | 1 | 1 | **2** | **2** | 1 | 1 |

## 4. Umbral para descartar contexto irrelevante

Se usa la similitud del componente semántico para el primer documento de la fusión.

| Fusión | Método | Componente semántico | Menor similitud de un acierto | Mayor similitud sin respuesta | Umbral sugerido |
|---|---|---|---|---|---|
| lexico+minilm-multi | RRF | minilm-multi | 0.422 | 0.307 | 0.364 |
| lexico+minilm-multi | COMBSUM | minilm-multi | 0.422 | 0.307 | 0.364 |
| lexico+e5-multi | RRF | e5-multi | 0.829 | 0.835 | no separa |
| lexico+e5-multi | COMBSUM | e5-multi | 0.829 | 0.835 | no separa |
| minilm-multi+e5-multi | RRF | minilm-multi | 0.422 | 0.353 | 0.387 |
| minilm-multi+e5-multi | COMBSUM | minilm-multi | 0.422 | 0.353 | 0.387 |
| lexico+minilm-multi+e5-multi | RRF | minilm-multi | 0.448 | 0.353 | 0.401 |
| lexico+minilm-multi+e5-multi | COMBSUM | minilm-multi | 0.448 | 0.307 | 0.378 |
