import {
  Bell,
  BookOpen,
  DesktopTower,
  Flask,
  Moon,
  Scroll,
  ShieldWarning,
  SignOut,
  Sun,
  UserCircle,
} from "@phosphor-icons/react";
import { NavLink } from "react-router-dom";
import { LogoMark } from "../ui/LogoMark";

const sectionIcons = {
  hosts: DesktopTower,
  alerts: Bell,
  knowledge: BookOpen,
  "audit-log": Scroll,
};

const iconButtonClass =
  "grid size-9 cursor-pointer place-items-center rounded-md text-white/70 transition hover:bg-white/10 hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand";

function SessionButtons({ theme, onToggleTheme, onLogout }) {
  const ThemeIcon = theme === "dark" ? Moon : Sun;
  const themeLabel = `Cambiar a tema ${theme === "dark" ? "claro" : "oscuro"}`;
  return (
    <div className="flex shrink-0 items-center gap-1">
      <button
        type="button"
        onClick={onToggleTheme}
        aria-label={themeLabel}
        title={themeLabel}
        className={iconButtonClass}
      >
        <ThemeIcon size={18} weight="duotone" aria-hidden="true" />
      </button>
      <button
        type="button"
        onClick={onLogout}
        aria-label="Cerrar sesión"
        title="Cerrar sesión"
        className={iconButtonClass}
      >
        <SignOut size={18} aria-hidden="true" />
      </button>
    </div>
  );
}

function ContainmentMode({ simulated }) {
  if (simulated == null) return null;
  const Icon = simulated ? Flask : ShieldWarning;
  return (
    <p
      title={
        simulated
          ? "Las contenciones se registran, pero no cambian la red"
          : "Las contenciones trasladan el equipo a la red de cuarentena"
      }
      className="flex items-center gap-2 text-xs whitespace-nowrap text-white/70"
    >
      <Icon size={17} weight="duotone" className="shrink-0 text-brand" aria-hidden="true" />
      {simulated ? "Contención simulada" : "Contención real"}
    </p>
  );
}

export function Sidebar({
  sections,
  unreadAlerts,
  simulatedMode,
  theme,
  onToggleTheme,
  user,
  onLogout,
}) {
  const sessionButtons = (
    <SessionButtons theme={theme} onToggleTheme={onToggleTheme} onLogout={onLogout} />
  );

  return (
    <div className="flex flex-col border-b border-white/10 bg-nav text-white/70 md:sticky md:top-0 md:h-screen md:border-r md:border-b-0 md:p-4 md:pt-6">
      <div className="flex items-center justify-between gap-3 px-4 pt-2.5 md:px-2 md:pt-0 md:pb-7">
        <div className="flex items-center gap-2.5">
          <LogoMark className="size-6 text-brand md:size-7" />
          <span className="font-semibold tracking-tight text-white">Centinela-IA</span>
        </div>
        <div className="flex items-center gap-2 md:hidden">
          <ContainmentMode simulated={simulatedMode} />
          {sessionButtons}
        </div>
      </div>

      <nav
        aria-label="Secciones"
        className="grid grid-cols-4 gap-1 p-2 md:flex md:flex-col md:p-0"
      >
        {sections.map(({ id, label }) => {
          const SectionIcon = sectionIcons[id];
          return (
            <NavLink
              key={id}
              to={`/panel/${id}`}
              className="relative flex flex-col items-center gap-1 rounded-lg px-1 py-2 text-xs whitespace-nowrap transition hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-brand aria-[current=page]:bg-white/12 aria-[current=page]:font-medium aria-[current=page]:text-white md:flex-row md:gap-3 md:px-3 md:py-2.5 md:text-sm"
            >
              {({ isActive }) => (
                <>
                  <SectionIcon
                    size={19}
                    weight={isActive ? "fill" : "regular"}
                    aria-hidden="true"
                  />
                  <span className="md:flex-1">{label}</span>
                  {id === "alerts" && unreadAlerts > 0 && (
                    <span className="absolute top-1 left-[calc(50%+8px)] rounded-full bg-warn px-1.5 text-[11px] leading-[18px] font-medium text-surface md:static md:px-2 md:text-xs md:leading-5">
                      <span className="sr-only">, </span>
                      {unreadAlerts > 99 ? "99+" : unreadAlerts}
                      <span className="sr-only"> sin leer</span>
                    </span>
                  )}
                </>
              )}
            </NavLink>
          );
        })}
      </nav>

      <div className="mt-auto hidden md:block">
        <div className="px-2 pb-4">
          <ContainmentMode simulated={simulatedMode} />
        </div>
        <div className="flex items-center justify-between gap-2 border-t border-white/10 px-2 pt-4">
          <div className="flex min-w-0 items-center gap-2">
            <UserCircle size={25} className="shrink-0" aria-hidden="true" />
            <div className="min-w-0">
              <p className="truncate text-sm text-white/90" title={user?.email}>
                {user?.username}
              </p>
              <p className="text-xs">{user?.role === "admin" ? "Administrador" : "Analista"}</p>
            </div>
          </div>
          {sessionButtons}
        </div>
      </div>
    </div>
  );
}
