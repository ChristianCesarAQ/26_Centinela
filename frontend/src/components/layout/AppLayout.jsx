// Estructura general: barra lateral a la izquierda y contenido a la derecha.
export function AppLayout({ sidebar, children }) {
  return (
    <div className="grid min-h-screen md:grid-cols-[220px_1fr]">
      {sidebar}
      <main className="p-4 md:px-8 md:py-6">
        <div className="max-w-5xl">{children}</div>
      </main>
    </div>
  );
}