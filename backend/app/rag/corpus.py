"""Carga del corpus (backend/knowledge/*.txt) y fragmentación por secciones.

La fragmentación es la misma que se evaluó en rag_eval/ (estrategia "secciones"):
cada bloque separado por una línea en blanco es un fragmento, y a cada uno se le
antepone el título del documento para que no pierda su contexto.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

# Cambiar la forma de fragmentar obliga a reindexar: esta versión forma parte de
# la huella del índice.
CHUNKER_VERSION = "secciones-v1"


@dataclass(frozen=True)
class Document:
    id: str             # nombre del archivo sin .txt (p. ej. "Incidente_001")
    title: str          # primera línea del archivo
    kind: str           # "incidente", "politica" o "documento"
    text: str           # texto completo: es lo que recibe el agente
    date: str | None = None


@dataclass(frozen=True)
class Fragment:
    id: str             # "<documento>#<n>"
    doc_id: str
    section: str        # "encabezado", "DESCRIPCIÓN", "2. HOSTS PROTEGIDOS ...", etc.
    text: str


def _plain(text: str) -> str:
    """Mayúsculas sin tildes, para comparar títulos."""
    t = unicodedata.normalize("NFKD", text.upper())
    return "".join(ch for ch in t if not unicodedata.combining(ch))


def _kind(title: str) -> str:
    plain = _plain(title)
    if plain.startswith("INCIDENTE"):
        return "incidente"
    if plain.startswith("POLITICA"):
        return "politica"
    return "documento"


def load_documents(folder: Path) -> list[Document]:
    """Lee todos los .txt de la carpeta, ordenados por nombre."""
    if not folder.is_dir():
        raise FileNotFoundError(f"No existe la carpeta de conocimiento: {folder}")
    documents = []
    for path in sorted(folder.glob("*.txt")):
        try:
            # utf-8-sig acepta archivos con o sin BOM (el Bloc de notas lo agrega).
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as e:
            raise ValueError(f"{path.name} no está guardado en UTF-8") from e
        text = text.replace("\r\n", "\n").strip()
        if not text:
            log.warning("%s está vacío: se omite", path.name)
            continue
        if "Ã" in text:  # una tilde guardada dos veces se ve como "Ã³"
            log.warning("%s parece tener tildes corruptas; revisa su codificación", path.name)
        title = text.splitlines()[0].strip()
        date = re.search(r"^Fecha:\s*(.+)$", text, flags=re.MULTILINE)
        documents.append(Document(
            id=path.stem, title=title, kind=_kind(title), text=text,
            date=date.group(1).strip() if date else None,
        ))
    if not documents:
        raise ValueError(f"No hay documentos .txt con contenido en {folder}")
    return documents


def split_sections(doc: Document) -> list[Fragment]:
    blocks = [b.strip() for b in re.split(r"\n\s*\n", doc.text) if b.strip()]
    fragments = []
    for i, block in enumerate(blocks):
        section = "encabezado" if i == 0 else block.splitlines()[0].strip()
        text = block if i == 0 else f"{doc.title}\n{block}"
        fragments.append(Fragment(f"{doc.id}#{i}", doc.id, section, text))
    return fragments
