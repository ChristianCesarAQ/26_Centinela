"""Altas, ediciones y bajas de documentos en la carpeta de conocimiento."""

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
    pass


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
        # El id pasa a ser nombre de archivo, por eso se limita a caracteres seguros.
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
        """Devuelve el contenido anterior para poder deshacer."""
        path = self._path(doc_id)
        data = clean_text(text).encode("utf-8")
        if not path.exists():
            raise DocumentNotFound(doc_id)
        previous = path.read_bytes()
        self._write(path, data)
        return previous

    def remove(self, doc_id: str) -> bytes:
        """Devuelve el contenido anterior para poder deshacer."""
        path = self._path(doc_id)
        if not path.exists():
            raise DocumentNotFound(doc_id)
        if len(list(self.folder.glob("*.txt"))) <= 1:
            raise LastDocument(doc_id)
        previous = path.read_bytes()
        path.unlink()
        return previous

    def restore(self, doc_id: str, previous: bytes | None) -> None:
        path = self._path(doc_id)
        if previous is None:
            path.unlink(missing_ok=True)
        else:
            self._write(path, previous)

    def _write(self, path: Path, data: bytes) -> None:
        # Se escribe en un temporal y se reemplaza, para no dejar un archivo a medias.
        self.folder.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.folder, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
