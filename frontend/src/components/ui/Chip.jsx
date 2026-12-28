// tone: "ok" | "danger" | "warn" | "muted"
//
// Tailwind solo genera las clases que aparecen completas en el código, por lo que no deben
// componerse a partir de "tone".
const tones = {
  ok: "bg-ok-soft text-ok",
  danger: "bg-danger-soft text-danger",
  warn: "bg-warn-soft text-warn",
  muted: "bg-surface-2 text-muted",
};

export function Chip({ tone = "muted", children }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full align-middle whitespace-nowrap px-2.5 py-0.5 text-xs font-medium ${tones[tone]}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
      {children}
    </span>
  );
}