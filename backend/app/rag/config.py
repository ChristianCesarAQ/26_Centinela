"""Parámetros del RAG.

Los valores por defecto proceden de la evaluación documentada en rag_eval/ y pueden
ajustarse mediante variables de entorno.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

# Equivale a /app en el contenedor y a backend/ en una ejecución local.
BACKEND_DIR = Path(__file__).resolve().parents[2]

# Modelo multilingüe seleccionado en rag_eval/. Debe coincidir con RAG_MODEL en el
# Dockerfile, que lo incorpora a la imagen: en ejecución no se permite descargarlo.
DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


@dataclass(frozen=True)
class RagConfig:
    model_name: str = DEFAULT_MODEL
    knowledge_dir: Path = BACKEND_DIR / "knowledge"
    # Con None el índice reside en memoria, como en las pruebas y la evaluación.
    chroma_dir: Path | None = BACKEND_DIR / "chroma_data"
    collection: str = "conocimiento"
    top_k: int = 3           # máximo de documentos que recibe el agente
    rrf_k: int = 60          # valor habitual de Reciprocal Rank Fusion
    threshold: float = 0.36  # similitud mínima; calibrada con una muestra reducida (ver README)

    def __post_init__(self) -> None:
        if not isinstance(self.model_name, str) or not self.model_name.strip():
            raise ValueError("model_name debe ser un texto no vacío")
        if not isinstance(self.knowledge_dir, Path):
            raise ValueError("knowledge_dir debe ser una ruta Path")
        if self.chroma_dir is not None and not isinstance(self.chroma_dir, Path):
            raise ValueError("chroma_dir debe ser una ruta Path o None")
        if not isinstance(self.collection, str) or not self.collection.strip():
            raise ValueError("collection debe ser un texto no vacío")
        if type(self.top_k) is not int or self.top_k < 1:
            raise ValueError("top_k debe ser un entero mayor que cero")
        if type(self.rrf_k) is not int or self.rrf_k < 1:
            raise ValueError("rrf_k debe ser un entero mayor que cero")
        if (
            isinstance(self.threshold, bool)
            or not isinstance(self.threshold, (int, float))
            or not isfinite(self.threshold)
            or not 0 <= self.threshold <= 1
        ):
            raise ValueError("threshold debe ser un número finito entre 0 y 1")

    @classmethod
    def from_env(cls) -> "RagConfig":
        env = os.environ.get
        return cls(
            model_name=env("RAG_MODEL", DEFAULT_MODEL),
            knowledge_dir=Path(env("RAG_KNOWLEDGE_DIR", str(BACKEND_DIR / "knowledge"))),
            chroma_dir=Path(env("RAG_CHROMA_DIR", str(BACKEND_DIR / "chroma_data"))),
            collection=env("RAG_COLLECTION", "conocimiento"),
            top_k=int(env("RAG_TOP_K", "3")),
            rrf_k=int(env("RAG_RRF_K", "60")),
            threshold=float(env("RAG_THRESHOLD", "0.36")),
        )
