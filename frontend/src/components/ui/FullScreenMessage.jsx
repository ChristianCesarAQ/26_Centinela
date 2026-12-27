// Sustituye a la aplicación cuando no puede mostrarse: carga, error o falta de permisos.
export function FullScreenMessage({ title, children }) {
  return (
    <div className="grid min-h-screen place-items-center bg-bg p-6 text-center">
      <div className="max-w-md">
        <h1 className="mb-2 text-xl font-semibold">{title}</h1>
        <div className="text-muted">{children}</div>
      </div>
    </div>
  );
}