// Textos de la portada. Solo deben describir capacidades implementadas.

export const FLOW_STEPS = [
  {
    id: "observe",
    title: "Observa la actividad",
    text: "El sensor resume la actividad de red de cada equipo: puertos, destinos, paquetes SYN y tamaño medio.",
  },
  {
    id: "score",
    title: "Detecta desviaciones",
    text: "Un modelo entrenado solo con tráfico normal mide cuánto se aleja cada equipo y le asigna un puntaje entre 0 y 1.",
  },
  {
    id: "context",
    title: "Añade contexto",
    text: "El agente consulta las políticas e incidentes previos de la organización antes de formular una respuesta.",
  },
  {
    id: "decide",
    title: "Aplica las políticas",
    text: "Un motor determinista valida cada acción. La lista blanca y los límites configurados no se pueden omitir.",
  },
  {
    id: "contain",
    title: "Contiene y deja registro",
    text: "Si se autoriza, el equipo pasa a cuarentena mediante comandos firmados. La contención vence y queda auditada.",
  },
];

export const SECURITY_POINTS = [
  {
    id: "signed",
    title: "Integridad de las acciones",
    text: "Los comandos de contención se firman con ECDSA e incluyen marca de tiempo y nonce para limitar falsificaciones y repeticiones.",
  },
  {
    id: "guardrails",
    title: "Políticas independientes de la IA",
    text: "Un motor determinista valida la lista blanca y el límite de acciones por hora antes de ejecutar una acción.",
  },
  {
    id: "ttl",
    title: "Contención con vencimiento",
    text: "La contención se revierte automáticamente, salvo que un administrador la confirme.",
  },
  {
    id: "access",
    title: "Acceso protegido",
    text: "Autenticación con Argon2id, cookies HttpOnly, protección CSRF y permisos diferenciados para administración y análisis.",
  },
  {
    id: "audit",
    title: "Registro auditable",
    text: "Cada revisión y cada acción quedan asociadas al usuario que las realizó.",
  },
  {
    id: "knowledge",
    title: "Contexto de tu organización",
    text: "El agente consulta las políticas y los incidentes propios de la organización para aportar contexto a sus propuestas.",
  },
];