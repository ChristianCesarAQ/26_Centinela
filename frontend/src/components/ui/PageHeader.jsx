// Título y descripción que abren cada sección.
export function PageHeader({ title, description }) {
  return (
    <header className="mb-5">
      <h1 className="mb-1 text-[22px] font-semibold">{title}</h1>
      <p className="max-w-[64ch] text-muted">{description}</p>
    </header>
  );
}