import { CONTAINMENT_TTL_SECONDS } from "../../config/constants";

const ttlMinutes = CONTAINMENT_TTL_SECONDS / 60;

// Datos de la página de inicio. Solo se describe lo que el sistema ya hace

export const HERO_FACTS = [
  { label: "Ventana de análisis", value: "10 s" },
  { label: "Atributos por equipo", value: "6" },
  { label: "Reversión automática", value: `${ttlMinutes} min` },
];

export const FLOW_STEPS = [
  {
    id: "observe",
    title: "Observa",
    text: "El sensor resume cada 10 segundos lo que hace cada equipo: puertos, destinos, paquetes SYN y tamaño medio.",
  },
  {
    id: "score",
    title: "Puntúa",
    text: "Un Isolation Forest compara ese comportamiento con la línea base y devuelve un puntaje de 0 a 1.",
  },
  {
    id: "context",
    title: "Contextualiza",
    text: "El agente consulta las políticas e incidentes previos de la organización (RAG) antes de decidir.",
  },
  {
    id: "decide",
    title: "Decide",
    text: "Un motor de políticas sin IA puede vetar cualquier acción: la lista blanca es inviolable.",
  },
  {
    id: "contain",
    title: "Contiene y registra",
    text: "El equipo pasa a una red de cuarentena con comandos firmados, se revierte solo y queda auditado.",
  },
];

export const SECURITY_POINTS = [
  {
    id: "signed",
    title: "Comandos firmados",
    text: "Cada acción de contención se firma (ECDSA) con marca de tiempo y nonce, para que no pueda falsificarse ni repetirse.",
  },
  {
    id: "guardrails",
    title: "Reglas que la IA no puede saltarse",
    text: "Un motor determinista aplica la lista blanca y el límite de acciones por hora antes de cualquier acción.",
  },
  {
    id: "ttl",
    title: "Reversión automática",
    text: `Toda contención vence a los ${ttlMinutes} minutos, salvo que un administrador la confirme.`,
  },
  {
    id: "access",
    title: "Acceso controlado",
    text: "Contraseñas con Argon2id, sesiones en cookies HttpOnly, protección CSRF y roles de administrador y analista.",
  },
  {
    id: "audit",
    title: "Trazabilidad",
    text: "Cada revisión y cada acción quedan registradas junto con el usuario que las realizó.",
  },
  {
    id: "knowledge",
    title: "Conocimiento de tu organización",
    text: "El agente decide con las políticas e incidentes propios, no solo con conocimiento genérico.",
  },
];