// Puntaje 0.91 -> "0,91" 
export function formatScore(score) {
  return score.toFixed(2).replace(".", ",");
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