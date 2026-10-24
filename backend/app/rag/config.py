"""Configuración del RAG.

Los valores por defecto son los que eligió la evaluación de rag_eval/ y se pueden
cambiar con variables de entorno sin tocar el código.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# /app dentro del contenedor; backend/ cuando se ejecuta en local.
BACKEND_DIR = Path(__file__).resolve().parents[2]

# Elegido en rag_eval/ (informe eval_20261014_035241): multilingüe, Hit@1 0,58 solo
# y 0,67 en búsqueda híbrida, con umbral utilizable. El Dockerfile usa el mismo
# nombre para descargarlo al construir la imagen.
DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


@dataclass(frozen=True)
class RagConfig:
    model_name: str = DEFAULT_MODEL
    knowledge_dir: Path = BACKEND_DIR / "knowledge"
    # None = índice en memoria (pruebas y evaluación); si no, carpeta persistente.
    chroma_dir: Path | None = BACKEND_DIR / "chroma_data"
    collection: str = "conocimiento"
    top_k: int = 3          # documentos que recibe el agente
    rrf_k: int = 60         # constante estándar de Reciprocal Rank Fusion
    threshold: float = 0.36  # similitud semántica mínima (provisional, ver README)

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
