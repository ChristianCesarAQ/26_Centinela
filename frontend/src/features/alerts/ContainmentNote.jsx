import { Flask, Info, ShieldWarning } from "@phosphor-icons/react";
import { containmentNote } from "./containmentMode";

const ICONS = { simulated: Flask, real: ShieldWarning, unknown: Info };

// Aclara junto a los botones si la contención modifica la red o solo se simula.
export function ContainmentNote({ alert, simulatedMode }) {
  const note = containmentNote(alert, simulatedMode);
  if (!note) return null;
  const Icon = ICONS[note.kind];
  return (
    <p className="mt-3 flex items-start gap-2 text-sm">
      <Icon size={18} weight="duotone" className="mt-px shrink-0 text-muted" aria-hidden="true" />
      <span>{note.text}</span>
    </p>
  );
}
