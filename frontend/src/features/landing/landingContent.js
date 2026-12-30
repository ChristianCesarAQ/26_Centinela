// Textos de la portada. Solo deben describir capacidades implementadas, y las cifras deben
// coincidir con PolicyConfig (backend/app/policy/models.py) y con docs/evaluacion.md.

export const FLOW_STEPS = [
  {
    title: "Medir",
    text: "El sensor resume cada segundo la actividad de cada equipo: puertos, destinos y conexiones fallidas.",
  },
  {
    title: "Detectar",
    text: "Un modelo entrenado solo con tráfico normal puntúa entre 0 y 1 cuánto se aleja esa actividad de lo habitual.",
  },
  {
    title: "Analizar",
    text: "Un agente con un modelo de lenguaje compara la alerta con las políticas y los incidentes anteriores.",
  },
  {
    title: "Decidir",
    text: "Un motor de reglas fijas, y no el modelo de lenguaje, elige la respuesta.",
  },
  {
    title: "Contener",
    text: "El equipo de origen pasa a una red de cuarentena y vuelve a la suya al vencer el plazo.",
  },
];

export const RESPONSES = [
  {
    id: "auto",
    title: "Aísla sin esperar",
    text: "Score de 0,70 o más, confianza del análisis de 0,85 o más y al menos 15 puertos distintos. Tres por hora como máximo.",
  },
  {
    id: "confirm",
    title: "Pide aprobación",
    text: "Score de 0,40 o más cuando falta alguna de esas condiciones, o si el origen es externo: aprobarlo lo bloquea en el firewall.",
  },
  {
    id: "escalate",
    title: "Avisa y no aísla",
    text: "El origen es un equipo protegido o sin registrar. La alerta queda con prioridad para una persona.",
  },
  {
    id: "log",
    title: "Solo registra",
    text: "Score menor de 0,40 o análisis con una confianza menor de 0,60.",
  },
];

export const SAFEGUARDS = [
  {
    title: "Simulada por defecto",
    text: "La contención no cambia la red hasta que se configura de forma explícita, y el panel siempre indica el modo.",
  },
  {
    title: "Reversible",
    text: "Vence a los 30 minutos como máximo, salvo que un administrador la mantenga.",
  },
  {
    title: "Órdenes firmadas",
    text: "Cada orden se firma con ECDSA e incluye fecha y un identificador de un solo uso, para rechazar copias y falsificaciones.",
  },
  {
    title: "Con registro",
    text: "La bitácora guarda cada alerta, decisión y contención, y quién la revisó.",
  },
];

export const RESULTS = [
  { label: "Escaneos rápidos detectados", value: "15 de 16" },
  { label: "Escaneos lentos detectados", value: "9 de 9" },
  { label: "Barridos de red detectados", value: "15 de 15" },
  { label: "Falsas alarmas por equipo y hora", value: "0,6" },
  { label: "Alertas legítimas aisladas sin aprobación", value: "0 de 75" },
];
