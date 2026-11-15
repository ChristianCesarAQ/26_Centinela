// Contenedor blanco con bordes redondeados, usado en todas las secciones.
export function Card({ className = "", children }) {
  return <div className={`rounded-lg bg-surface ${className}`}>{children}</div>;
}