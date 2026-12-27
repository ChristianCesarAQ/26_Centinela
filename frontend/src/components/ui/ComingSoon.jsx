import { PageHeader } from "./PageHeader";

export function ComingSoon({ title }) {
  return (
    <PageHeader
      title={title}
      description="Esta sección se construye en un próximo pull request."
    />
  );
}