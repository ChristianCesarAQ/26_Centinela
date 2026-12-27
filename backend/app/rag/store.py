"""Escritura segura de documentos en la carpeta de conocimiento.

``replace`` y ``remove`` devuelven el contenido previo para que el llamador pueda
restaurarlo si falla la indexación.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

DOC_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}")
MAX_TEXT_CHARS = 20_000


class InvalidDocument(ValueError):
    pass


class DocumentExists(Exception):
    pass


class DocumentNotFound(Exception):
    pass


class LastDocument(Exception):
    """Eliminarlo dejaría el corpus vacío, y sin documentos el RAG no puede iniciarse."""


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise InvalidDocument("El documento no puede estar vacío")
    if len(text) > MAX_TEXT_CHARS:
        raise InvalidDocument(f"El documento supera {MAX_TEXT_CHARS} caracteres")
    return text


class DocumentStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def _path(self, doc_id: str) -> Path:
        # El identificador forma parte de la ruta: restringir los caracteres impide
        # acceder a archivos fuera de la carpeta.
        if not DOC_ID_PATTERN.fullmatch(doc_id):
            raise InvalidDocument(
                "El identificador admite letras, números, guion y guion bajo (máximo 64)"
            )
        return self.folder / f"{doc_id}.txt"

    def create(self, doc_id: str, text: str) -> None:
        path = self._path(doc_id)
        data = clean_text(text).encode("utf-8")
        if path.exists():
            raise DocumentExists(doc_id)
        self._write(path, data)

    def replace(self, doc_id: str, text: str) -> bytes:
        """Sustituye un documento existente y devuelve su contenido previo."""
        path = self._path(doc_id)
        data = clean_text(text).encode("utf-8")
        if not path.exists():
            raise DocumentNotFound(doc_id)
        previous = path.read_bytes()
        self._write(path, data)
        return previous

    def remove(self, doc_id: str) -> bytes:
        """Elimina un documento y devuelve su contenido previo."""
        path = self._path(doc_id)
        if not path.exists():
            raise DocumentNotFound(doc_id)
        if len(list(self.folder.glob("*.txt"))) <= 1:
            raise LastDocument(doc_id)
        previous = path.read_bytes()
        path.unlink()
        return previous

    def restore(self, doc_id: str, previous: bytes | None) -> None:
        """Repone el contenido previo; None indica que el documento no existía."""
        path = self._path(doc_id)
        if previous is None:
            path.unlink(missing_ok=True)
        else:
            self._write(path, previous)

    def _write(self, path: Path, data: bytes) -> None:
        # os.replace es atómico: un lector ve el documento anterior o el nuevo, nunca un
        # contenido parcial. El temporal debe residir en el mismo sistema de archivos.
        self.folder.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.folder, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
