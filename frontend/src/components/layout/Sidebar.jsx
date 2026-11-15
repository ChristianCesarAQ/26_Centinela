// Barra de navegación lateral (en pantallas chicas pasa a ser horizontal).
export function Sidebar({ sections, current, onSelect, pendingAlerts, onToggleTheme, user, onLogout }) {
  return (
    <nav
      aria-label="Secciones"
      className="flex flex-row gap-1 overflow-x-auto bg-nav p-2.5 text-white/70 md:flex-col md:p-3 md:pt-5"
    >
      <div className="hidden px-2.5 pb-2 md:block">
        <div className="text-[17px] font-semibold text-white">Centinela-IA</div>
        <div className="text-xs text-white/50">Red vlan-corp</div>
      </div>

      {sections.map((section) => (
        
        <button
          key={section.id}
          type="button"
          onClick={() => onSelect(section.id)}
          aria-current={current === section.id ? "page" : undefined}
          className={`flex cursor-pointer items-center justify-between rounded-md px-2.5 py-2 text-left whitespace-nowrap hover:bg-white/10 aria-[current=page]:bg-white/15 aria-[current=page]:font-medium aria-[current=page]:text-white`}
        >
          {section.label}
          {section.id === "alerts" && pendingAlerts > 0 && (
            <span className="ml-2 rounded-full bg-warn px-2 text-xs text-white">
              {pendingAlerts}
            </span>
          )}
        </button>
        
      ))}
      <button
        type="button"
        onClick={onLogout}
        className="cursor-pointer rounded-md px-2.5 py-2 whitespace-nowrap hover:bg-white/10 md:hidden"
      >
        Salir
      </button>

      <div className="mt-auto hidden p-2.5 text-sm text-white/50 md:block">
        {/* [DEMO] Estado fijo. Cuando exista el sensor real, vendrá del backend. */}
        <span className="text-ok">●</span> Sensor capturando
        <div className="font-mono text-xs">br-vlancorp</div>
        <button
          type="button"
          onClick={onToggleTheme}
          className="mt-2.5 cursor-pointer rounded-md bg-white/10 px-2.5 py-1.5 text-white/70 hover:bg-white/15"
        >
          Cambiar tema
        </button>
                {user && (
          <div className="mt-3 border-t border-white/10 pt-3">
            <div className="truncate text-white/80" title={user.email}>
              {user.username}
            </div>
            <div className="text-xs">
              {user.role === "admin" ? "Administrador" : "Analista"}
            </div>
            <button
              type="button"
              onClick={onLogout}
              className="mt-2 cursor-pointer rounded-md bg-white/10 px-2.5 py-1.5 text-white/70 hover:bg-white/15"
            >
              Cerrar sesión
            </button>
          </div>
        )}
      </div>
    </nav>
  );
}