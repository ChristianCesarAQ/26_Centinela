import { SCORE_THRESHOLDS } from "../../config/constants";
import { formatScore } from "../../utils/format";
import { getBand } from "../../utils/scoring";

const BAND_TEXT = {
  log: "solo registro",
  confirm: "requiere confirmación",
  auto: "admite contención automática",
};

// Sitúa el score en las bandas de la política. Es orientativo: la decisión considera
// también la confianza del análisis, los puertos contactados, la protección del host y el
// límite horario.
export function ScoreScale({ score }) {
  const { confirm, auto } = SCORE_THRESHOLDS;
  const position = Math.min(1, Math.max(0, score)) * 100;

  return (
    <div className="my-4">
      <div
        role="img"
        aria-label={`Puntaje ${formatScore(score)}: ${BAND_TEXT[getBand(score)]}`}
        className="relative"
      >
        <div className="flex h-3.5 overflow-hidden rounded-[7px]">
          <span className="bg-line" style={{ width: `${confirm * 100}%` }} />
          <span className="bg-warn" style={{ width: `${(auto - confirm) * 100}%` }} />
          <span className="bg-danger" style={{ width: `${(1 - auto) * 100}%` }} />
        </div>
        <span
          className="absolute -top-[5px] h-6 w-[3px] rounded-sm bg-ink"
          style={{ left: `calc(${position}% - 1px)` }}
        />
      </div>
      <div className="mt-2 flex flex-wrap justify-between gap-x-3 text-[12.5px] text-muted">
        <span>Solo registro: menos de {formatScore(confirm)}</span>
        <span>
          Confirmación: {formatScore(confirm)} a {formatScore(auto)}
        </span>
        <span>Admite contención automática: {formatScore(auto)} o más</span>
      </div>
      <p className="mt-1 text-xs text-muted">
        Score de anomalía del detector; no representa una probabilidad. La decisión depende también
        de la confianza del análisis y de los puertos contactados.
      </p>
    </div>
  );
}
