# 1. La IA recomienda y un motor de reglas decide

**Estado:** aceptada (octubre de 2026). Se añadió el mínimo de puertos en diciembre de 2026.

## Contexto

Aislar un equipo por error interrumpe el trabajo de alguien. Un modelo de lenguaje resume bien el
contexto, pero puede equivocarse, inventar datos o dejarse influir por el texto que recibe, y su
respuesta no es reproducible.

## Decisión

El modelo solo devuelve datos: confianza, duración, justificación y documentos citados. Un motor de
políticas sin IA los combina con el score, los puertos, el tipo de equipo y el límite horario, y toma
la decisión. El modelo no recibe herramientas ni elige el equipo afectado.

## Alternativas

- **Agente con acceso a herramientas de contención.** Más flexible, pero una respuesta errónea o
  manipulada se convertiría en una acción.
- **Solo reglas.** Más simple y reproducible. Según la
  [evaluación](../evaluacion.md#mejora-la-ia-a-las-reglas-solas), hoy decide igual de bien. El modelo
  se mantiene por la explicación y el contexto que ofrece a quien revisa, no porque mejore la
  decisión.

## Consecuencias

- La decisión puede probarse sin red ni modelo, y repetirse con los mismos datos.
- Sin modelo, el sistema sigue funcionando: exige aprobación humana.
- La confianza del modelo no basta para aislar. Con los primeros límites, basados en score y
  confianza, 67 de 75 alertas legítimas habrían acabado en un aislamiento; exigir 15 puertos distintos
  lo redujo a ninguna.
- Los umbrales deben volver a medirse al cambiar de modelo o de red.
