// Isotipo de Centinela-IA. Es decorativo y se oculta a las tecnologías de asistencia.
export function LogoMark({ className = "h-6 w-6" }) {
  return (
    <svg viewBox="0 0 32 32" className={className} fill="none" aria-hidden="true">
      <path
        d="M16 3 5 7v8c0 7 4.6 11.8 11 14 6.4-2.2 11-7 11-14V7L16 3Z"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinejoin="round"
      />
      <circle cx="16" cy="15" r="4" fill="currentColor" />
    </svg>
  );
}