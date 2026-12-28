const REASONS = {
  dst_ports_distinct: ["puerto distinto", "puertos distintos"],
  dst_ips_distinct: ["equipo contactado", "equipos contactados"],
  failed_connections: ["conexión fallida", "conexiones fallidas"],
};

// Compara la actividad con los valores habituales que calcula el sensor. Devuelve null si la
// alerta no los incluye, y una lista vacía si lo inusual es la combinación y no un valor.
export function unusualValues(features, usualMax) {
  if (!features || !usualMax) return null;
  return Object.entries(REASONS)
    .filter(([key]) => features[key] > usualMax[key])
    .map(([key, [one, many]]) => ({
      key,
      observed: features[key],
      label: features[key] === 1 ? one : many,
      usual: usualMax[key],
    }));
}
