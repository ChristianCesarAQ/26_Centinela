"""Carga del corpus (backend/knowledge/*.txt) y fragmentación por secciones.

Cada bloque separado por una línea en blanco es una sección. Las secciones que
superan la ventana del embedder se dividen en partes tokenizadas y conservan el
título del documento para no perder contexto.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger(__name__)

# Cambiar la forma de fragmentar obliga a reindexar: esta versión forma parte de
# la huella del índice.
CHUNKER_VERSION = "secciones-token-v2"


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


def _split_text_by_tokens(
    text: str,
    max_tokens: int,
    count_tokens: Callable[[str], int | None],
    prefix: str = "",
) -> list[str]:
    words = text.split()
    chunks: list[str] = []
    current: list[str] = []

    for word in words:
        body = " ".join([*current, word])
        candidate = f"{prefix}\n{body}" if prefix else body
        token_count = count_tokens(candidate)
        if current and token_count is not None and token_count > max_tokens:
            body = " ".join(current)
            chunks.append(f"{prefix}\n{body}" if prefix else body)
            current = [word]
        else:
            current.append(word)

    if current:
        body = " ".join(current)
        chunks.append(f"{prefix}\n{body}" if prefix else body)
    return chunks


def split_sections(
    doc: Document,
    max_tokens: int | None = None,
    count_tokens: Callable[[str], int | None] | None = None,
) -> list[Fragment]:
    blocks = [b.strip() for b in re.split(r"\n\s*\n", doc.text) if b.strip()]
    fragments = []
    for i, block in enumerate(blocks):
        section = "encabezado" if i == 0 else block.splitlines()[0].strip()
        prefix = "" if i == 0 else doc.title
        text = block if not prefix else f"{prefix}\n{block}"
        if max_tokens and count_tokens and count_tokens(text) > max_tokens:
            parts = _split_text_by_tokens(block, max_tokens, count_tokens, prefix)
        else:
            parts = [text]

        for part_index, part in enumerate(parts):
            part_section = section
            if len(parts) > 1:
                part_section = f"{section} (parte {part_index + 1}/{len(parts)})"
            fragment_id = (
                f"{doc.id}#{i}"
                if len(parts) == 1
                else f"{doc.id}#{i}.{part_index}"
            )
            fragments.append(
                Fragment(
                    fragment_id,
                    doc.id,
                    part_section,
                    part,
                )
            )
    return fragments
