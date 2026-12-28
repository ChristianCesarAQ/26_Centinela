import { useEffect } from "react";

export function useDocumentTitle(section) {
  useEffect(() => {
    document.title = section ? `${section} · Centinela-IA` : "Centinela-IA";
  }, [section]);
}
