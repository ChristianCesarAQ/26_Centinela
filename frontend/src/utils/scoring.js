import { SCORE_THRESHOLDS } from "../config/constants";

// Dado un puntaje, devuelve a qué banda de decisión pertenece:
//   "log"     -> solo registro
//   "confirm" -> requiere aprobación del administrador
//   "auto"    -> contención automática
export function getBand(score) {
  if (score >= SCORE_THRESHOLDS.auto) return "auto";
  if (score >= SCORE_THRESHOLDS.confirm) return "confirm";
  return "log";
}