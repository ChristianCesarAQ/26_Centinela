import { useCountdown } from "../../hooks/useCountdown";
import { formatCountdown } from "../../utils/format";

export function ContainmentCountdown({ expiresAt }) {
  const secondsLeft = useCountdown(expiresAt);
  if (secondsLeft === null) return null;

  return (
    <span className="text-[13.5px] text-muted md:ml-auto">
      {secondsLeft > 0 ? (
        <>
          Reversión automática en{" "}
          <b role="timer" className="font-mono text-warn">
            {formatCountdown(secondsLeft)}
          </b>
        </>
      ) : (
        // En 00:00 el backend revierte; el siguiente polling trae la alerta actualizada.
        "Revirtiendo contención…"
      )}
    </span>
  );
}
