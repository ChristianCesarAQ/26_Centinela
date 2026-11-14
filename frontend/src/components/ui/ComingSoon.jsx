import { PageHeader } from "./PageHeader";

// Marcador para secciones que se construyen en los siguientes PR.
export function ComingSoon({ title }) {
  return (
    <PageHeader
      title={title}
      description="Esta sección se construye en un próximo pull request."
    />
  );
}