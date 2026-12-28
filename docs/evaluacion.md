# Evaluación del detector

Mide si el sensor distingue los ataques del uso legítimo de la red, y lo compara con una regla
simple para comprobar qué aporta el aprendizaje automático.

```bash
./scripts/evaluate-detector.sh
```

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

## Método

La grabación se reproduce con el código de ventanas y episodios del propio sensor. Se mide:

- **Por ventanas:** precisión, recall y F1. Una ventana es de ataque si coincide con uno.
- **Por ataques:** cuántos generan una alerta y cuánto tarda.
- **Falsas alarmas:** por equipo y hora, y cuántas alcanzan el score que permite un aislamiento
  autónomo (0,70).

La regla de referencia alerta si un equipo supera el máximo de puertos o de destinos observado en
`train`. Dispone de la misma información que el modelo: solo tráfico legítimo.

## Punto de partida

Resultados en `validation`:

| Métrica | Modelo actual | Regla simple |
|---|---|---|
| Precisión | 0,27 | **0,80** |
| Recall | 0,66 | **0,68** |
| F1 | 0,38 | **0,74** |
| Escaneos rápidos detectados | 15 de 15 | 15 de 15 |
| Escaneos lentos detectados | 9 de 9 | 9 de 9 |
| Barridos detectados | 2 de 16 | **6 de 16** |
| Falsas alarmas por equipo y hora | 42 | **4** |
| Falsas alarmas con score de aislamiento autónomo | 19 | **7** |

**La regla supera al modelo.** El modelo se entrenó con un laboratorio casi en silencio y
considera anómala cualquier actividad habitual, como una descarga o una copia de seguridad.
Detecta los escaneos lentos, pero alerta de casi todos los equipos.

La regla tampoco es suficiente:

- Seis de sus siete falsas alarmas son servidores que responden a muchos clientes. El número de
  destinos incluye las respuestas, y debería contar solo las conexiones que inicia el equipo.
- No distingue un barrido de hasta 17 equipos de las comprobaciones de un administrador.

Sus alertas no tienen gravedad: todas valen 1, por lo que no puede graduar la respuesta.

## Límites

- El tráfico es sintético y breve. Los porcentajes sirven para comparar detectores en este
  laboratorio y no predicen el comportamiento en una red real.
- Con 40 ataques, una diferencia de uno o dos no es concluyente.
- La interfaz virtual agrupa segmentos TCP, de modo que los tamaños de paquete superan los de una
  red física.
- No se evalúan ataques sin exploración, como el uso de credenciales robadas.
- La semilla fija las decisiones de cada equipo, no los instantes exactos. Lo reproducible es la
  evaluación sobre las grabaciones publicadas.
