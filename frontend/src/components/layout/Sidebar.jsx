import {
  Bell,
  BookOpen,
  DesktopTower,
  Moon,
  Scroll,
  ShieldCheck,
  SignOut,
  Sun,
  UserCircle,
} from "@phosphor-icons/react";

const sectionIcons = {
  hosts: DesktopTower,
  alerts: Bell,
  knowledge: BookOpen,
  "audit-log": Scroll,
};

export function Sidebar({
  sections,
  current,
  onSelect,
  unreadAlerts,
  theme,
  onToggleTheme,
  user,
  onLogout,
}) {
  const ThemeIcon = theme === "dark" ? Moon : Sun;
  const nextTheme = theme === "dark" ? "claro" : "oscuro";

  return (
    <nav
      aria-label="Secciones"
      className="flex flex-row gap-1 overflow-x-auto border-b border-white/10 bg-nav p-2.5 text-white/70 md:sticky md:top-0 md:h-screen md:flex-col md:border-b-0 md:border-r md:p-4 md:pt-6"
    >
      <div className="hidden items-center gap-3 px-2 pb-7 md:flex">
        <span className="grid size-10 place-items-center rounded-xl bg-brand/15 text-brand">
          <ShieldCheck size={25} weight="duotone" aria-hidden="true" />
        </span>
        <div>
          <div className="text-base font-semibold tracking-tight text-white">Centinela-IA</div>
          <div className="mt-0.5 text-xs text-white/50">Panel de seguridad</div>
        </div>
      </div>

      {sections.map((section) => {
        const SectionIcon = sectionIcons[section.id] || DesktopTower;
        const isCurrent = current === section.id;
        return (
          <button
            key={section.id}
            type="button"
            onClick={() => onSelect(section.id)}
            aria-current={isCurrent ? "page" : undefined}
            className="flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2.5 text-left text-sm whitespace-nowrap transition hover:bg-white/10 aria-[current=page]:bg-white/12 aria-[current=page]:font-medium aria-[current=page]:text-white"
          >
            <SectionIcon
              size={19}
              weight={isCurrent ? "fill" : "regular"}
              aria-hidden="true"
            />
            <span className="flex-1">{section.label}</span>
            {section.id === "alerts" && unreadAlerts > 0 && (
              <span
                aria-label={`${unreadAlerts} alertas no leídas`}
                title={`${unreadAlerts} alertas no leídas`}
                className="rounded-full bg-warn px-2 py-0.5 text-xs text-white"
              >
                {unreadAlerts > 99 ? "99+" : unreadAlerts}
              </span>
            )}
          </button>
        );
      })}

      <div className="mt-auto hidden border-t border-white/10 px-2 pt-5 text-xs text-white/55 md:block">
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <UserCircle size={25} className="shrink-0 text-white/70" aria-hidden="true" />
            <div className="min-w-0">
              <p className="truncate text-sm text-white/90" title={user?.email}>
                {user?.username}
              </p>
              <p className="text-[11px] capitalize">
                {user?.role === "admin" ? "Administrador" : "Analista"}
              </p>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-1">
            <button
              type="button"
              onClick={onToggleTheme}
              aria-label={`Cambiar a tema ${nextTheme}`}
              title={`Cambiar a tema ${nextTheme}`}
              className="grid size-8 place-items-center rounded-md text-white/70 transition hover:bg-white/10 hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
            >
              <ThemeIcon size={18} weight="duotone" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={onLogout}
              aria-label="Cerrar sesión"
              title="Cerrar sesión"
              className="grid size-8 place-items-center rounded-md text-white/70 transition hover:bg-white/10 hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
            >
              <SignOut size={18} aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>

      <div className="ml-auto flex shrink-0 items-center gap-1 md:hidden">
        <button
          type="button"
          onClick={onToggleTheme}
          aria-label={`Cambiar a tema ${nextTheme}`}
          title={`Cambiar a tema ${nextTheme}`}
          className="grid size-9 place-items-center rounded-md text-white/70 hover:bg-white/10 hover:text-white"
        >
          <ThemeIcon size={18} aria-hidden="true" />
        </button>
        <button
          type="button"
          onClick={onLogout}
          aria-label="Cerrar sesión"
          title={`Cerrar sesión de ${user?.username ?? ""}`}
          className="grid size-9 place-items-center rounded-md text-white/70 hover:bg-white/10 hover:text-white"
        >
          <SignOut size={18} aria-hidden="true" />
        </button>
      </div>
    </nav>
  );
}
