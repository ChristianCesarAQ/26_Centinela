// Puntaje 0.91 -> "0,91"; sin dato -> "—"
export function formatScore(score) {
  if (score == null) return "—";
  return score.toFixed(2).replace(".", ",");
}

// "a1b2c3d4-0000-4000-8000-000000000001" -> "a1b2c3d4". Los ids de ejemplo ("A-104") quedan igual.
export function formatAlertId(id) {
  return id.length > 12 ? id.slice(0, 8) : id;
}

// 1800 segundos -> "30:00"
export function formatCountdown(totalSeconds) {
  const minutes = String(Math.floor(totalSeconds / 60)).padStart(2, "0");
  const seconds = String(totalSeconds % 60).padStart(2, "0");
  return `${minutes}:${seconds}`;
}

// 1.4 -> "1,4", 2140 -> "2140"
export function formatNumber(value) {
  return value.toLocaleString("es-ES", { maximumFractionDigits: 2, useGrouping: false });
}

// "2026-10-14T15:20:00Z" -> "hace 2 min"
export function formatRelativeTime(isoDate) {
  const minutes = Math.floor((Date.now() - new Date(isoDate).getTime()) / 60000);
  if (minutes < 1) return "hace un momento";
  if (minutes < 60) return `hace ${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `hace ${hours} h`;
  return `hace ${Math.floor(hours / 24)} d`;
}