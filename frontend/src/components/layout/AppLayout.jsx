// Estructura general: barra lateral a la izquierda y contenido a la derecha.
export function AppLayout({ sidebar, children }) {
  return (
    <div className="grid min-h-screen md:grid-cols-[232px_minmax(0,1fr)]">
      {sidebar}
      <main className="min-w-0 p-4 md:px-8 md:py-6">
        <div className="mx-auto w-full max-w-[1680px]">{children}</div>
      </main>
    </div>
  );
}