// Mensaje a pantalla completa (comprobando sesión, error de conexión, sin permiso).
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