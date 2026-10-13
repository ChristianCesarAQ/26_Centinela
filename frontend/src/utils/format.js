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