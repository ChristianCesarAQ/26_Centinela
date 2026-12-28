# Sensor

Observa el tráfico de la red, mide la actividad de cada equipo y avisa cuando se aleja de lo normal.

## Cómo funciona

1. **Captura** las cabeceras de los paquetes de una interfaz. No analiza su contenido.
2. **Agrupa** la actividad de cada origen en ventanas de 10 segundos, calculadas cada segundo.
3. **Puntúa** la ventana con una mezcla gaussiana, que aprende qué combinaciones de valores son
   habituales a partir de tráfico normal. No necesita ejemplos de ataques.
4. **Agrupa en episodios.** Tras la primera ventana anómala espera tres segundos para reunir evidencia
   y envía una alerta. La repite si el alcance crece un 50 % o tras 15 minutos.
5. **Entrega** la alerta a la API. Si no responde, la guarda en disco y la reintenta.

| Atributo | Qué delata |
|---|---|
| `dst_ports_distinct` | Un escaneo: muchos puertos en poco tiempo |
| `dst_ips_distinct` | Un barrido: el mismo intento contra muchos equipos |
| `failed_connections` | Exploración: quien no conoce la red prueba servicios que no existen |

El score va de 0 a 1 y vale 0,40 en el límite de lo normal. La alerta incluye además otros atributos y
los valores habituales, para que una persona pueda entenderla.

## Uso

Docker Compose lo inicia con el resto del laboratorio:

```bash
docker compose logs -f sensor
```

El modelo se entrena al construir la imagen, a partir de `data/baseline.jsonl`. En otra red hay que
sustituir ese archivo por tráfico propio, grabado con `collect_baseline.py` **sin ataques en curso**:
lo que contenga se considerará normal.

Las variables se describen en [configuracion.md](../docs/configuracion.md#sensor).

## Pruebas

```bash
./scripts/test-sensor.sh          # cálculo de atributos, episodios y entrega
./scripts/evaluate-detector.sh    # calidad del detector sobre tráfico etiquetado
```

La elección del modelo y sus límites están en la
[evaluación](../docs/evaluacion.md#el-detector-mejora-a-una-regla-simple).
