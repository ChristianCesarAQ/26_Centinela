import { useCallback } from "react";

// Alterna entre tema claro y oscuro. Guarda la elección en el atributo
// data-theme de <html>, que es lo que leen las variables de index.css.
// (No se guarda en localStorage: es una decisión de la demo.)
export function useTheme() {
  const toggleTheme = useCallback(() => {
    const root = document.documentElement;
    const isDark = root.dataset.theme
      ? root.dataset.theme === "dark"
      : window.matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = isDark ? "light" : "dark";
  }, []);

  return { toggleTheme };
}