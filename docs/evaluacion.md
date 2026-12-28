# Evaluación

Centinela combina detección de anomalías, un modelo de lenguaje y reglas. Esta evaluación comprueba
qué aporta cada parte, incluidos los casos en los que no aporta nada.

## Resumen

| Pregunta | Supuesto inicial | Resultado |
|---|---|---|
| [¿El detector mejora a una regla simple?](#el-detector-mejora-a-una-regla-simple) | Sí, en ataques que ninguna medida delata por separado | **Sí en barridos** (15 de 15 frente a 10 de 15). Empata en escaneos y da una falsa alarma; la regla, ninguna |
| [¿Cuánto tráfico legítimo se aislaría por error?](#cuánto-tráfico-legítimo-se-aislaría-por-error) | Ninguno, si se exige score y confianza altos | **Era falso.** Se aislaban 67 de 75 alertas legítimas. Con un mínimo de 15 puertos, ninguna |
| [¿Mejora la IA a las reglas solas?](#mejora-la-ia-a-las-reglas-solas) | Sí, porque interpreta el contexto | **No.** Se aíslan los mismos ataques con y sin ella |
| [¿Cuánto se tarda en contener?](#cuánto-se-tarda-en-contener) | Segundos, sin intervención | **Sí:** unos 5 s desde la observación, casi todos de espera al modelo de lenguaje |
| [¿Encuentra el RAG el documento correcto?](#encuentra-el-rag-el-documento-correcto) | La búsqueda híbrida supera a la léxica | **Sin demostrar.** Está siempre entre los tres primeros, pero la ventaja no es significativa |

La limitación principal es común a todas: el tráfico es **sintético** y procede de un laboratorio. Los
resultados comparan alternativas entre sí; no predicen el comportamiento en una red real.

## Datos

El tráfico se graba entre contenedores con `sensor/evaluation/record.py`. Cada equipo sigue un
perfil y conserva su dirección durante toda la grabación.

| Tipo | Perfiles |
|---|---|
| Legítimo | Puestos de trabajo (DNS, web, correo), clientes de API, administración (SSH, comprobaciones periódicas), descargas, copias de seguridad y servidores |
| Ataque | Escaneo rápido (100 a 5000 puertos), escaneo lento (15 a 30 puertos, uno cada 0,4 a 1,5 s) y barrido de red (un puerto en 8 o más equipos) |

Los equipos atacantes mantienen su actividad normal, como haría un equipo comprometido.

| Partición | Uso | Equipos | Ataques | Paquetes |
|---|---|---|---|---|
| `train` | Ajustar los detectores, solo con tráfico legítimo | 25 | 0 | 124 725 |
| `validation` | Comparar y elegir | 34 | 40 | 263 025 |
| `test` | Medición final, una sola vez | 34 | 40 | 249 130 |

Son grabaciones independientes de tres minutos, con semillas distintas. Ninguna sesión aparece
en dos particiones: repartir ventanas de una misma sesión inflaría los resultados. Solo se
guardan las cabeceras de los paquetes.

Las decisiones usan además `decisions`, una cuarta grabación descrita en su apartado.

## ¿El detector mejora a una regla simple?

```bash
./scripts/evaluate-detector.sh                 # modelo y regla en la partición de validación
./scripts/evaluate-detector.sh --experiments   # experimentos con los que se eligió el modelo
```

### Método del detector

La grabación se reproduce con el código de ventanas y episodios del propio sensor. Se mide:

- **Por ventanas:** precisión, recall y F1. Una ventana es de ataque si coincide con uno.
- **Por ataques:** cuántos generan una alerta y cuánto tarda.
- **Falsas alarmas:** por equipo y hora, y cuántas alcanzan el score que permite un aislamiento
  autónomo (0,70).

La regla de referencia alerta si un equipo supera el máximo observado en `train` de cualquiera de
los atributos del modelo. Dispone de la misma información: solo tráfico legítimo.

### Resultados del detector

Medidos en `test`, una partición que no se utilizó para tomar ninguna decisión:

| Métrica | Modelo inicial | Regla simple | Modelo final |
|---|---|---|---|
| Precisión | 0,30 | **1,00** | 0,98 |
| Recall | 0,68 | 0,72 | **0,94** |
| F1 | 0,42 | 0,83 | **0,96** |
| Escaneos rápidos detectados | 16 de 16 | 15 de 16 | 15 de 16 |
| Escaneos lentos detectados | 9 de 9 | 9 de 9 | 9 de 9 |
| Barridos detectados | 1 de 15 | 10 de 15 | **15 de 15** |
| Falsas alarmas por equipo y hora | 40 | **0** | 0,6 |
| Falsas alarmas con score de aislamiento autónomo | 20 | **0** | **0** |

El modelo final detecta los barridos que escapan a la regla, a cambio de una falsa alarma en un
equipo de administración. El escaneo rápido no detectado empezó 1,5 segundos antes del final de
la grabación, y el sensor espera tres para reunir evidencia. Desde que comienza un ataque, la
alerta tarda unos 4 segundos en los escaneos rápidos y barridos, y 6,5 en los lentos (medianas).

Los cinco barridos de diferencia van todos a favor del modelo, pero son pocos: la prueba exacta de
McNemar da p = 0,06.

### Cómo se eligió el modelo

El modelo inicial era un Isolation Forest entrenado con un laboratorio casi en silencio. En
`validation` obtenía un F1 de 0,38, frente a 0,74 de una regla basada en puertos y destinos.

**Atributos.** La evaluación reveló dos errores de cálculo:

- El número de destinos incluía a quienes recibían una respuesta, de modo que un servidor con
  muchos clientes parecía un barrido. Ahora cuenta solo los equipos a los que el origen se dirige.
- La relación SYN/SYN-ACK contaba los SYN-ACK enviados en lugar de los recibidos, y equivalía al
  número de SYN.

Se añadió el número de **conexiones fallidas**: combinaciones de equipo y puerto que no aceptaron
la conexión. Es el atributo que más aporta, porque quien explora una red no sabe qué servicios
existen.

**Modelo.** Se comparó en `validation`, con cinco semillas por configuración. Las falsas alarmas
son por equipo y hora:

| Experimento | F1 | Rápidos (15) | Lentos (9) | Barridos (16) | Falsas alarmas |
|---|---|---|---|---|---|
| Regla: máximo de los tres atributos | 0,79 | 15 | 9 | 6 | 1,2 |
| Regla: percentil 99 | 0,83 | 15 | 9 | 11 | 4,7 |
| Isolation Forest, seis atributos originales | 0,30 ± 0,02 | 12,6 | 0 | 0 | 4,2 |
| Isolation Forest, atributos elegidos | 0,39 ± 0,07 | 13,8 | 2 | 1 | 4,4 |
| LOF | 0,89 | 15 | 9 | 16 | 6,4 |
| One-Class SVM | 0,91 | 15 | 9 | 14 | 3,5 |
| **Mezcla gaussiana, 3 componentes** | **0,97** | 15 | 9 | 16 | 1,4 |
| Mezcla, sin conexiones fallidas | 0,54 | 15 | 6 | 0 | 0 |
| Mezcla, sin destinos | 0,84 | 15 | 9 | 1 | 0 |
| Mezcla, sin puertos | 0,91 | 15 | 9 | 14 | 1,7 |
| Mezcla, 1 componente | 0,73 | 15 | 9 | 4 | 2,3 |
| Mezcla, 6 componentes | 0,96 ± 0,01 | 15 | 9 | 14,8 | 0,2 |
| Mezcla, entrenada con el 70 % de los equipos | 0,96 ± 0,01 | 15 | 9 | 16 | 2,1 |

Con datos realistas, Isolation Forest sigue por debajo de la regla: no extrapola, y puntúa casi
igual un escaneo de 5000 puertos que el valor más alto que vio al entrenarse. La verosimilitud de
una mezcla gaussiana sigue bajando al alejarse de lo normal.

Añadir el número o el tamaño de los paquetes elimina las falsas alarmas en `validation`, pero se
descartó. En las grabaciones los atacantes también navegan y los administradores apenas generan
tráfico: el modelo aprendería esa coincidencia y no el comportamiento del ataque.

**Score.** Expresa cuánto se aleja la ventana de lo normal: vale 0,40 en el límite, que es el
mínimo relevante para la política, y se acerca a 1 en los casos extremos. Antes se saturaba cerca
de 0,71 y no distinguía la gravedad.

**Explicación.** Cada alerta incluye los valores habituales (percentil 95) de los equipos que
contactan un número parecido de destinos, y el panel destaca los que se superan. No se usa la
contribución de cada atributo a la verosimilitud porque induce a error: los atributos se valoran en
conjunto y, en los barridos, señalaba los puertos en lugar de los equipos contactados. De las 141
alertas de `validation` y `decisions`, 137 superan algún valor habitual, y los 51 barridos
señalan el número de equipos. En las otras cuatro lo inusual es la combinación, y así se indica.
El modelo de lenguaje no recibe estos valores, porque la política se ajustó sin ellos.

La CI repite la evaluación en `validation` y falla si el F1 baja de 0,92, si hay más de tres falsas
alarmas por equipo y hora, o si alguna alcanza el score de aislamiento autónomo.

## ¿Cuánto tráfico legítimo se aislaría por error?

Detectar no basta: un aislamiento injusto interrumpe el trabajo de alguien. Se mide la decisión final
con el agente, el RAG, los prompts y la política de producción.

```bash
./scripts/evaluate-decisions.sh               # compara límites con las respuestas guardadas
./scripts/evaluate-decisions.sh --collect 3   # vuelve a consultar al modelo; tiene coste
```

**Datos.** `decisions` es otra grabación, con más equipos de administración, servidores de
monitorización, escaneos lentos y barridos. El detector solo dio una falsa alarma en ella, por lo
que los 75 casos legítimos proceden de un detector entrenado sin equipos de administración. Es
el peor caso: una red cuya línea base está incompleta y falsas alarmas con el score casi al
máximo. Los 69 ataques usan el detector normal. Cada alerta se consultó tres veces a
`gpt-6-luna` el 2026-12-27.

**Resultado.** Con los límites iniciales, basados en el score y la confianza, se aislaban sin
aprobación 67 de las 75 alertas legítimas. Ninguna combinación de límites de confianza lo
resuelve: con 0,95 todavía caían 21, y los ataques aislados bajaban de 34 a 13. La confianza
acompaña al score (correlación de 0,67) y añade poca información propia. Por el tráfico, un
servidor de monitorización y un barrido son casi iguales.

El número de puertos distintos sí los separa. La actividad legítima no pasó de 7, y los escaneos
rápidos superaron los 100:

| Mínimo de puertos | Legítimas aisladas (75) | Ataques aislados (69) | Ataques a aprobación |
|---|---|---|---|
| Ninguno | 67 | 34 | 34 |
| 8 | 0 | 28 | 41 |
| **15** | **0** | **17** | **51** |
| 30 | 0 | 14 | 54 |

Se eligió 15, el doble de lo observado, para dejar margen a redes con comprobaciones más
amplias. Todos los escaneos rápidos siguen aislándose sin intervención; los barridos y la mayoría
de los escaneos lentos esperan la aprobación de una persona. En `validation`, que no intervino en
la elección, ninguna de las 18 falsas alarmas del mismo detector incompleto alcanza el mínimo.

La CI falla si la política vuelve a aislar un caso legítimo o deja de aislar un escaneo rápido.

Ninguna de 75 no significa que el error sea imposible. Aunque los casos fueran independientes, y
proceden de pocos equipos, una tasa real de hasta el 4 % sería compatible con este resultado.

**Alcance.**

- El límite de tres aislamientos por hora no se aplica en el recuento; en producción acotaría el
  daño, pero no elegiría a quién aislar.
- Los ataques y los casos legítimos proceden de detectores distintos, por lo que sus confianzas no
  son comparables entre sí.
- Las 75 alertas legítimas pasan a aprobación. Una línea base incompleta sigue generando ruido, y
  la solución es completarla.
- Las respuestas se recogieron con la versión anterior de la política en la base de conocimiento.
  Otro modelo puede dar resultados distintos.

## ¿Mejora la IA a las reglas solas?

Sobre los mismos casos, se compara la decisión con las respuestas del modelo y la que tomarían las
reglas por sí solas, es decir, atendiendo al score y a los puertos. El mismo comando lo calcula.

| Media por repetición | Ataques aislados | A aprobación | Solo registro | Legítimas aisladas |
|---|---|---|---|---|
| **Política actual, con el modelo** | 17 | 51,3 | 0,7 | 0 |
| **Política actual, solo reglas** | 17 | 52 | 0 | 0 |
| Sin mínimo de puertos, con el modelo | 34 | 34,3 | 0,7 | 67 |
| Sin mínimo de puertos, solo reglas | 59 | 10 | 0 | 75 |

**La IA no mejora la decisión.** Cambia 9 de 489, y las 9 en el sentido equivocado: escaneos lentos y
barridos con pocas señales pasan de esperar aprobación a quedar solo registrados. Tampoco descarta
ninguna alerta legítima, que era lo que se esperaba de ella. Sin el mínimo de puertos habría evitado 8
de los 75 aislamientos injustos, a costa de no aislar 25 ataques.

**Por qué se mantiene.** Redacta la justificación y relaciona la alerta con incidentes y políticas
internas, lo que ayuda a la persona que aprueba. Esa utilidad **no se ha medido**. Un error
suyo puede retrasar una respuesta, pero no provocar un aislamiento que las reglas no permitan.

**Validez.** El mínimo de puertos se eligió con estos mismos casos, lo que favorece a las reglas. Además,
los casos tienen poco contexto: nombres neutros y cinco documentos. Un modelo podría aportar más con el
historial de cada equipo o las ventanas de mantenimiento. Se probó un solo modelo.

## ¿Cuánto se tarda en contener?

| Tramo | Mediana | Rango | Casos |
|---|---|---|---|
| Del inicio del ataque a la alerta: escaneo rápido o barrido | 4 s | — | `test` |
| Del inicio del ataque a la alerta: escaneo lento | 6,5 s | — | `test` |
| Análisis con el modelo de lenguaje y decisión | 3,8 s | 3,1 a 6,4 s | 14 |
| De la observación al equipo aislado | 4,8 s | 3,4 a 5,8 s | 5 |

Los dos últimos tramos se midieron en el laboratorio con `gpt-6-luna` y aislamiento real, a partir de las
marcas de tiempo de la base de datos. En la prueba de punta a punta, con un modelo simulado que responde
al instante, el equipo queda aislado 1,2 segundos después de la observación.

```bash
./scripts/test-e2e.sh   # muestra los tiempos de cada tramo
```

**Validez.** Son pocos casos, en un solo equipo y con un proveedor concreto. Las decisiones que esperan a
una persona tardan lo que tarde esa persona, y son la mayoría.

## ¿Encuentra el RAG el documento correcto?

Doce consultas etiquetadas sobre cinco documentos, y dos más sin respuesta posible. Hit@1 y Hit@3 indican
en cuántas el documento esperado queda primero o entre los tres primeros.

| Búsqueda | Hit@1 | Hit@3 | MRR |
|---|---|---|---|
| Léxica (TF-IDF) | 0,58 | 1,00 | 0,76 |
| Semántica multilingüe | 0,58 | 1,00 | 0,78 |
| **Híbrida (en uso)** | **0,67** | **1,00** | **0,83** |

El agente recibe tres documentos, así que en estas consultas siempre tuvo el correcto. La ventaja en Hit@1
es de una sola consulta frente a la léxica: con esta muestra **no es significativa**.

Los comandos para repetirlo y los modelos comparados están en
[`backend/rag_eval`](../backend/rag_eval/README.md).

## Límites

- El tráfico es sintético y breve. Los porcentajes sirven para comparar detectores en este
  laboratorio y no predicen el comportamiento en una red real.
- Con 40 ataques por partición, una diferencia de uno o dos no es concluyente.
- Las falsas alarmas restantes proceden de equipos de administración que comprueban servicios
  inexistentes en muchos equipos. Se parecen a un barrido y, en una red real, conviene revisar la
  línea base de esos equipos.
- Las tres particiones proceden del mismo generador de tráfico. En otra red hay que capturar una
  línea base propia con `sensor/collect_baseline.py`; sin ella, estos resultados no son
  aplicables.
- Las métricas del detector indican si el sensor alerta, no la decisión posterior. La primera alerta de un
  escaneo lento reúne pocos puertos y puede quedar solo registrada; el sensor avisa de nuevo si el
  alcance de la ventana crece un 50 %. En escaneos aún más lentos puede no llegar a crecer tanto, y
  la siguiente alerta espera al recordatorio de 15 minutos.
- Los resultados de `test` se obtuvieron cuando el sensor repetía la alerta al triplicarse el
  alcance. Con el criterio actual, los de `validation` no cambian.
- La interfaz virtual agrupa segmentos TCP, de modo que los tamaños de paquete superan los de una
  red física.
- No se evalúan ataques sin exploración, como el uso de credenciales robadas.
- La semilla fija las decisiones de cada equipo, no los instantes exactos. Lo reproducible es la
  evaluación sobre las grabaciones publicadas.

## Trabajos relacionados

| Solución | Qué hace | Diferencia con Centinela |
|---|---|---|
| Firewall | Aplica reglas sobre el tráfico que lo atraviesa | No ve lo que ocurre entre equipos de un mismo segmento. Centinela no lo sustituye |
| [Suricata](https://docs.suricata.io/en/latest/what-is-suricata.html) | Motor maduro de detección y prevención de intrusiones | Reconoce muchos más ataques y soporta mucho más tráfico. Podría actuar como detector en lugar del propio |
| [Wazuh](https://documentation.wazuh.com/current/user-manual/capabilities/active-response/index.html) | Ejecuta respuestas en los equipos al cumplirse una condición, con reversión automática opcional | Actúa mediante un agente en cada equipo; Centinela, desde la red. La reversión por tiempo es la misma idea |
| [Darktrace](https://www.darktrace.com/darktrace-autonomous-response) | Aprende el comportamiento normal y responde de forma autónoma o con confirmación humana | Es lo más parecido en concepto: puede bloquear conexiones concretas o limitar un equipo a su actividad habitual. Producto comercial y cerrado |
| [CrowdStrike Falcon](https://www.crowdstrike.com/en-gb/resources/videos/how-to-contain-an-infected-system/) | Aísla un equipo desde su agente y conserva la comunicación con su nube y las IP permitidas | Actúa en el propio equipo, dentro o fuera de la oficina |
