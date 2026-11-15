import { Monitor } from "@phosphor-icons/react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Chip } from "../../components/ui/Chip";
import { formatRelativeTime } from "../../utils/format";

function lastSeenLabel(value) {
  if (!value || Number.isNaN(new Date(value).getTime())) return "Sin registro";
  return formatRelativeTime(value);
}

export function HostList({
  hosts,
  onRelease,
  onKeep,
  busyId,
  busyAction,
  canRelease,
  canKeep,
}) {
  return (
    <section aria-labelledby="host-list-title">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
        <div>
          <p className="mb-1 text-xs font-semibold uppercase tracking-[0.12em] text-accent">
            Inventario
          </p>
          <h2 id="host-list-title" className="text-base font-semibold">
            Equipos de la red
          </h2>
        </div>
        <span className="text-xs text-muted">Actualización automática cada 10 s</span>
      </div>
      <Card className="overflow-hidden border border-line">
        {hosts.length === 0 ? (
          <div className="px-5 py-12 text-center">
            <Monitor size={30} className="mx-auto mb-2 text-muted" aria-hidden="true" />
            <p className="font-medium">No hay hosts que coincidan</p>
            <p className="mt-1 text-sm text-muted">Prueba con otros términos o filtros.</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[760px] border-collapse text-left">
              <thead className="bg-surface-2">
                <tr className="text-xs uppercase tracking-wide text-muted">
                  <th scope="col" className="px-4 py-3 font-medium">Host</th>
                  <th scope="col" className="px-4 py-3 font-medium">Dirección IP</th>
                  <th scope="col" className="px-4 py-3 font-medium">Alertas activas</th>
                  <th scope="col" className="px-4 py-3 font-medium">Estado</th>
                  <th scope="col" className="px-4 py-3 font-medium">Última actividad</th>
                  <th scope="col" className="px-4 py-3 text-right font-medium">Acciones</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {hosts.map((host) => {
                  const quarantined = host.status === "quarantined";
                  const protectedHost = host.protected || host.status === "protected";
                  const busy = busyId === host.id;

                  return (
                    <tr key={host.id} className="transition hover:bg-surface-2/70">
                      <th scope="row" className="px-4 py-3.5 font-medium">
                        <span className="flex items-center gap-2.5">
                          <span
                            className={`grid size-8 place-items-center rounded-lg ${
                              quarantined ? "bg-danger-soft text-danger" : "bg-accent/10 text-accent"
                            }`}
                          >
                            <Monitor size={17} weight="duotone" aria-hidden="true" />
                          </span>
                          <span>
                            <span className="block">{host.name}</span>
                            {host.registered === false && (
                              <span className="mt-0.5 block text-xs font-normal text-muted">
                                No registrado
                              </span>
                            )}
                          </span>
                        </span>
                      </th>
                      <td className="px-4 py-3.5 font-mono text-[13px] text-muted">{host.ip}</td>
                      <td className="px-4 py-3.5">
                        {host.activeAlerts > 0 ? (
                          <Chip tone="warn">{host.activeAlerts}</Chip>
                        ) : (
                          <span className="text-sm text-muted">0</span>
                        )}
                      </td>
                      <td className="px-4 py-3.5">
                        {quarantined ? (
                          <Chip tone="danger">En cuarentena</Chip>
                        ) : protectedHost ? (
                          <Chip tone="muted">Protegido</Chip>
                        ) : (
                          <Chip tone="ok">Operativo</Chip>
                        )}
                      </td>
                      <td className="px-4 py-3.5 text-sm text-muted">
                        {lastSeenLabel(host.lastSeen)}
                      </td>
                      <td className="px-4 py-3.5 text-right">
                        {quarantined && (canRelease || canKeep) ? (
                          <span className="inline-flex items-center gap-2">
                            {canKeep && (
                              <Button
                                size="sm"
                                disabled={busy}
                                onClick={() => {
                                  if (window.confirm(`¿Mantener la contención de ${host.name} sin vencimiento?`)) {
                                    onKeep(host.id);
                                  }
                                }}
                              >
                                {busy && busyAction === "keep" ? "Guardando…" : "Mantener"}
                              </Button>
                            )}
                            {canRelease && (
                              <Button
                                size="sm"
                                disabled={busy}
                                onClick={() => {
                                  if (window.confirm(`¿Liberar de cuarentena a ${host.name}?`)) {
                                    onRelease(host.id);
                                  }
                                }}
                                className="border border-danger/40 text-danger hover:bg-danger-soft"
                              >
                                {busy && busyAction === "release" ? "Liberando…" : "Liberar"}
                              </Button>
                            )}
                          </span>
                        ) : quarantined ? (
                          <span className="text-xs text-muted">Requiere administrador</span>
                        ) : (
                          <span className="text-xs text-muted">—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </section>
  );
}
