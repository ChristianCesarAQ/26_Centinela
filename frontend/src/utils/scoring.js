import { SCORE_THRESHOLDS } from "../config/constants";

// Banda de la política que corresponde a un score:
//   "log"      solo registro
//   "confirm"  requiere aprobación de un administrador
//   "auto"     admite contención automática
export function getBand(score) {
  if (score >= SCORE_THRESHOLDS.auto) return "auto";
  if (score >= SCORE_THRESHOLDS.confirm) return "confirm";
  return "log";
}