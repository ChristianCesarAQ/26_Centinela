import { Card } from "../../components/ui/Card";
import { SEGMENTS } from "../../config/constants";

// Muestra qué hosts hay en cada segmento de red.
// Se arma a partir de la lista de hosts, no está escrito a mano:
// si un host cambia de segmento, el mapa cambia solo.
const columns = [
  { segment: SEGMENTS.corp, className: "" },
  { segment: SEGMENTS.mgmt, className: "" },
  { segment: SEGMENTS.quarantine, className: "text-danger" },
];

export function TopologyMap({ hosts }) {
  return (
    <div className="mb-4 grid gap-3 md:grid-cols-[2fr_1fr_1fr]">
      {columns.map(({ segment, className }) => {
        const members = hosts.filter((host) => host.segments.includes(segment));
        const isQuarantine = segment === SEGMENTS.quarantine;

        return (
          <Card key={segment} className="px-4 py-3.5">
            <h3 className={`mb-2.5 text-sm font-medium ${className || "text-muted"}`}>
              {segment}
            </h3>
            {members.length === 0 ? (
              <span className="text-muted">Vacía</span>
            ) : (
              members.map((host) => (
                <span
                  key={host.id}
                  className={`mr-1.5 mb-1.5 inline-block rounded-md px-2.5 py-1 text-sm ${
                    isQuarantine ? "bg-danger-soft text-danger" : "bg-surface-2"
                  }`}
                >
                  {host.name}
                </span>
              ))
            )}
          </Card>
        );
      })}
    </div>
  );
}