import { useState } from "react";
import { useAuth } from "../../auth/useAuth";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Chip } from "../../components/ui/Chip";
import { useKnowledge } from "../../hooks/useKnowledge";

export function KnowledgePage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const kb = useKnowledge();

  // mode: "view" | "create" | "edit"
  const [mode, setMode] = useState("view");
  const [draftId, setDraftId] = useState("");
  const [draftText, setDraftText] = useState("");
  const [notice, setNotice] = useState(null);

  const startCreate = () => {
    kb.clearActionError();
    setNotice(null);
    setDraftId("");
    setDraftText("");
    setMode("create");
  };

  const startEdit = () => {
    if (!kb.selectedDoc) return;
    kb.clearActionError();
    setNotice(null);
    setDraftId(kb.selectedDoc.id);
    setDraftText(kb.selectedDoc.text);
    setMode("edit");
  };

  const handleSelect = async (docId) => {
    setNotice(null);
    setMode("view");
    await kb.selectDocument(docId);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setNotice(null);
    if (mode === "create") {
      const ok = await kb.saveNew({ id: draftId.trim(), text: draftText });
      if (ok) {
        setMode("view");
        setNotice("Documento creado e indexado.");
      }
    } else if (mode === "edit" && kb.selectedDoc) {
      const ok = await kb.saveEdit(kb.selectedDoc.id, draftText);
      if (ok) {
        setMode("view");
        setNotice("Documento actualizado e indexado.");
      }
    }
  };

  const handleDelete = async () => {
    if (!kb.selectedDoc) return;
    const confirmed = window.confirm(
      `¿Eliminar el documento "${kb.selectedDoc.title || kb.selectedDoc.id}"? Esta acción no se puede deshacer.`,
    );
    if (!confirmed) return;
    setNotice(null);
    const ok = await kb.remove(kb.selectedDoc.id);
    if (ok) {
      setMode("view");
      setNotice("Documento eliminado.");
    }
  };

  const handleReindex = async () => {
    setNotice(null);
    const ok = await kb.reindex();
    if (ok) {
      setNotice("Índice vectorial reconstruido correctamente.");
    }
  };

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Base de conocimiento</h1>
          <p className="text-sm text-muted">
            Runbooks, políticas y guías de respuesta usadas por el agente RAG.
          </p>
        </div>

        {isAdmin && (
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              disabled={kb.busy}
              onClick={handleReindex}
            >
              Reindexar
            </Button>
            <Button
              size="sm"
              disabled={kb.busy}
              onClick={startCreate}
            >
              Nuevo documento
            </Button>
          </div>
        )}
      </header>

      {kb.error && (
        <div className="rounded-md border border-danger/40 bg-danger-soft/40 px-3.5 py-2.5 text-sm text-danger">
          {kb.error}
        </div>
      )}

      {kb.actionError && (
        <div className="rounded-md border border-danger/40 bg-danger-soft/40 px-3.5 py-2.5 text-sm text-danger">
          {kb.actionError}
        </div>
      )}

      {notice && (
        <div className="rounded-md border border-ok/40 bg-ok-soft/40 px-3.5 py-2.5 text-sm">
          {notice}
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-[320px_1fr]">
        {/* Lista de documentos */}
        <Card className="overflow-hidden self-start">
          {kb.loading ? (
            <div className="p-4 text-sm text-muted">Cargando documentos...</div>
          ) : kb.documents.length === 0 ? (
            <div className="p-4 text-sm text-muted">
              No hay documentos en la base de conocimiento.
            </div>
          ) : (
            kb.documents.map((doc) => {
              const selected = mode !== "create" && kb.selectedDoc?.id === doc.id;
              return (
                <button
                  key={doc.id}
                  type="button"
                  onClick={() => handleSelect(doc.id)}
                  aria-current={selected ? "true" : undefined}
                  className="block w-full cursor-pointer border-b border-bg px-3.5 py-3 text-left last:border-b-0 hover:bg-surface-2 aria-[current=true]:bg-accent-soft aria-[current=true]:shadow-[inset_3px_0_0_var(--accent)]"
                >
                  <div className="font-medium">{doc.title || doc.id}</div>
                  <div className="mt-0.5 font-mono text-xs text-muted">{doc.id}</div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                    {doc.kind && <Chip tone="muted">{doc.kind}</Chip>}
                    <span className="text-xs text-muted">
                      {doc.fragments} {doc.fragments === 1 ? "fragmento" : "fragmentos"}
                    </span>
                  </div>
                </button>
              );
            })
          )}
        </Card>

        {/* Detalle o Formulario de creación/edición */}
        <Card className="p-4">
          {mode === "create" || mode === "edit" ? (
            <form onSubmit={handleSubmit} className="space-y-3.5">
              <div className="flex items-center justify-between border-b border-bg pb-2.5">
                <h2 className="font-semibold">
                  {mode === "create"
                    ? "Nuevo documento de conocimiento"
                    : `Editando: ${kb.selectedDoc?.title || kb.selectedDoc?.id}`}
                </h2>
              </div>

              {mode === "create" && (
                <div>
                  <label className="mb-1 block text-sm font-medium" htmlFor="doc-id">
                    Identificador único (solo letras, números, guiones y guion bajo)
                  </label>
                  <input
                    id="doc-id"
                    type="text"
                    required
                    maxLength={64}
                    pattern="^[A-Za-z0-9_-]+$"
                    placeholder="ej. runbook-escaneo-puertos"
                    value={draftId}
                    onChange={(e) => setDraftId(e.target.value)}
                    className="w-full rounded-md border border-bg bg-surface px-3 py-2 font-mono text-sm"
                  />
                </div>
              )}

              <div>
                <label className="mb-1 block text-sm font-medium" htmlFor="doc-text">
                  Contenido (Markdown)
                </label>
                <textarea
                  id="doc-text"
                  required
                  rows={16}
                  placeholder="# Título del documento&#10;&#10;Escribe aquí el procedimiento o política..."
                  value={draftText}
                  onChange={(e) => setDraftText(e.target.value)}
                  className="w-full rounded-md border border-bg bg-surface p-3 font-mono text-sm leading-relaxed"
                />
              </div>

              <div className="flex flex-wrap justify-end gap-2 pt-1">
                <Button
                  type="button"
                  size="sm"
                  disabled={kb.busy}
                  onClick={() => setMode("view")}
                >
                  Cancelar
                </Button>
                <Button type="submit" size="sm" disabled={kb.busy}>
                  {kb.busy ? "Guardando..." : "Guardar documento"}
                </Button>
              </div>
            </form>
          ) : kb.loadingDetail ? (
            <div className="py-8 text-center text-sm text-muted">
              Cargando contenido del documento...
            </div>
          ) : kb.selectedDoc ? (
            <div className="space-y-3.5">
              <div className="flex flex-wrap items-start justify-between gap-2 border-b border-bg pb-3">
                <div>
                  <h2 className="text-lg font-semibold">
                    {kb.selectedDoc.title || kb.selectedDoc.id}
                  </h2>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
                    <span className="font-mono">{kb.selectedDoc.id}</span>
                    {kb.selectedDoc.date && <span>• {kb.selectedDoc.date}</span>}
                    <span>• {kb.selectedDoc.characters} caracteres</span>
                    <span>• {kb.selectedDoc.fragments} fragmentos</span>
                  </div>
                </div>

                {isAdmin && (
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" disabled={kb.busy} onClick={startEdit}>
                      Editar
                    </Button>
                    <Button size="sm" disabled={kb.busy} onClick={handleDelete}>
                      Eliminar
                    </Button>
                  </div>
                )}
              </div>

              <pre className="whitespace-pre-wrap break-words rounded-md bg-bg/60 p-3.5 font-mono text-[13px] leading-relaxed">
                {kb.selectedDoc.text}
              </pre>
            </div>
          ) : (
            <div className="py-12 text-center text-sm text-muted">
              Selecciona un documento de la lista para ver su contenido
              {isAdmin ? " o crea uno nuevo." : "."}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
