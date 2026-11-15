import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Chip } from "../../components/ui/Chip";
import { formatScore } from "../../utils/format";

// Tabla con el estado de cada host. Los hosts en cuarentena se resaltan
// en rojo y muestran el botón "Liberar host".
// Recibe un arreglo de hosts (ver data/mock/hosts.js para su forma).
export function HostList({ hosts, onRelease }) {
  // La API no entrega puntaje por host: la columna solo aparece si hay datos.
  const showScore = hosts.some((host) => host.last_score != null);

  return (
    <Card className="overflow-x-auto">
      <table className="w-full min-w-[560px] border-collapse text-left">
        <thead>
          <tr className="text-sm text-muted">
            <th className="px-3.5 py-2.5 font-medium">Host</th>
            <th className="px-3.5 py-2.5 font-medium">Dirección</th>
            <th className="px-3.5 py-2.5 font-medium">Segmento</th>
            <th className="px-3.5 py-2.5 font-medium">Estado</th>
            {showScore && <th className="px-3.5 py-2.5 font-medium">Puntaje</th>}
            <th className="px-3.5 py-2.5" />
          </tr>
        </thead>
        <tbody>
          {hosts.map((host) => {
            const quarantined = host.status === "quarantined";
            return (
              <tr
                key={host.id}
                className={`border-t border-bg ${quarantined ? "bg-danger-soft/40" : ""}`}
              >
                <td className="px-3.5 py-3 font-semibold">{host.name}</td>
                <td className="px-3.5 py-3 font-mono text-[13px]">{host.ip}</td>
                <td className="px-3.5 py-3 text-muted">{host.segments.join(" / ")}</td>
                <td className="px-3.5 py-3">
                  <span className="flex flex-wrap gap-1.5">
                    {quarantined ? (
                      <Chip tone="danger">En cuarentena</Chip>
                    ) : (
                      <Chip tone="ok">Normal</Chip>
                    )}
                    {host.whitelisted && <Chip tone="muted">Lista blanca</Chip>}
                  </span>
                </td>
                {showScore && (
                  <td className="px-3.5 py-3 font-mono text-[13px]">
                    {formatScore(host.last_score)}
                  </td>
                )}
                <td className="px-3.5 py-3">
                  {quarantined && (
                    <Button size="sm" onClick={() => onRelease(host.id)}>
                      Liberar host
                    </Button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </Card>
  );
}
