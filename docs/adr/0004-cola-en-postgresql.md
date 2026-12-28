# 4. La cola de análisis vive en PostgreSQL

**Estado:** aceptada (diciembre de 2026).

## Contexto

Analizar una alerta tarda unos segundos y depende de un servicio externo. En la versión 1.0.0 el
análisis se hacía dentro de la petición del sensor: si el modelo de lenguaje no respondía, la alerta
se perdía.

## Decisión

La API guarda la alerta y su trabajo pendiente en la misma transacción y responde `202`. Un
procesador toma los trabajos de la tabla `analysis_jobs` con `SELECT … FOR UPDATE SKIP LOCKED`, que
permite varios procesos sin que dos tomen el mismo.

## Alternativas

- **Redis u otro sistema de colas.** Más rápido con mucho volumen, pero es otro servicio que mantener
  y obliga a coordinar dos almacenes: una alerta guardada podría quedar sin encolar.
- **Tareas en memoria de FastAPI.** Se pierden al reiniciar.

## Consecuencias

- Una alerta aceptada no se pierde aunque caigan el modelo o el backend.
- Si el proceso se interrumpe, el plazo del trabajo vence y otro lo retoma.
- Hasta cinco intentos con espera creciente; después, un administrador puede reintentarlo.
- La cola se consulta cada segundo y la atienden dos hilos. Con unos 4 segundos por análisis, la
  capacidad estimada ronda las 30 alertas por minuto; el límite es el modelo, no PostgreSQL.
