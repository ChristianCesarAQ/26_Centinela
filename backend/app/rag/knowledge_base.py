"""Base de conocimiento con búsqueda híbrida, semántica y léxica.

La búsqueda semántica reconoce descripciones equivalentes; la léxica, términos técnicos
exactos. Cada consulta sigue estos pasos:

  1. Se comparan los fragmentos en ambos índices: ChromaDB con distancia coseno y TF-IDF.
  2. Cada documento adopta la similitud de su mejor fragmento en cada índice.
  3. Los dos rankings se combinan mediante RRF (ver fusion.py).
  4. De los ``top_k`` primeros se excluyen los que no alcanzan el umbral semántico.

Se busca por secciones, pero se devuelven documentos completos: el agente dispone del
incidente íntegro aunque la coincidencia se produjera en una sección secundaria.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections import Counter
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from .config import RagConfig
from .corpus import CHUNKER_VERSION, Fragment, load_documents, split_sections
from .fusion import rrf_fuse
from .lexical import TfidfIndex
from .store import DocumentStore

# ChromaDB lee esta variable al importarse, por lo que debe definirse antes.
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")

import chromadb
from chromadb.config import Settings
from chromadb.errors import NotFoundError

log = logging.getLogger(__name__)

MAX_CANDIDATES = 200  # fragmentos solicitados a ChromaDB en cada consulta
ADD_BATCH = 1000  # fragmentos enviados a ChromaDB en cada lote de indexación


class Embedder(Protocol):
    """Modelo de embeddings; ``max_tokens`` es None si no tiene límite conocido."""

    name: str
    max_tokens: int | None

    def encode(self, texts: list[str]) -> np.ndarray:
        """Devuelve un vector normalizado por cada texto."""

    def count_tokens(self, text: str) -> int | None: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer  # diferido: carga PyTorch

        try:
            from transformers.utils import logging as hf_logging

            hf_logging.set_verbosity_error()
        except ImportError:
            log.debug("transformers no permite ajustar el nivel de sus avisos")
        self.name = model_name
        self.model = SentenceTransformer(model_name, device="cpu")
        self.max_tokens = self.model.max_seq_length

    def encode(self, texts: list[str]) -> np.ndarray:
        # prompt="" anula el prefijo que algunos modelos añaden por defecto y que
        # alteraría los vectores respecto a la evaluación.
        return self.model.encode(
            list(texts),
            prompt="",
            batch_size=16,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )

    def count_tokens(self, text: str) -> int | None:
        try:
            return len(
                self.model.tokenizer(text, add_special_tokens=True, truncation=False)["input_ids"]
            )
        except Exception:
            return None


@dataclass
class Hit:
    """Documento recuperado, con las señales que explican su posición."""

    doc_id: str
    title: str
    kind: str
    date: str | None
    rank: int
    rrf_score: float
    semantic_similarity: float | None
    lexical_similarity: float | None
    semantic_section: str | None  # sección más próxima en significado
    lexical_section: str | None  # sección con más términos en común, si existe
    text: str  # documento completo


@dataclass
class SearchResult:
    query: str
    threshold: float
    relevant: bool  # al menos un documento supera el umbral
    results: list[Hit]  # documentos que recibe el agente
    discarded: list[Hit]  # candidatos bajo el umbral; se exponen para el diagnóstico
    elapsed_ms: float


def _round(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


class KnowledgeBase:
    """Mantiene sincronizados el corpus en disco y los índices semántico y léxico.

    Un bloqueo reentrante evita que una consulta observe un índice a medio reconstruir
    mientras se modifica un documento.
    """

    def __init__(self, config: RagConfig, embedder: Embedder | None = None, client=None) -> None:
        t0 = time.perf_counter()
        self.config = config
        self._lock = threading.RLock()
        self.embedder = embedder or SentenceTransformerEmbedder(config.model_name)
        self.client = client or self._make_client(config)
        self._load_corpus()
        self.load_seconds = round(time.perf_counter() - t0, 2)
        log.info(
            "Base de conocimiento lista: %d documentos, %d fragmentos, modelo %s, %s en %.1f s",
            len(self.documents),
            len(self.fragments),
            self.embedder.name,
            "índice reconstruido" if self.reindexed else "índice reutilizado",
            self.load_seconds,
        )

    def _load_corpus(self, force_reindex: bool = False) -> None:
        self.documents = {d.id: d for d in load_documents(self.config.knowledge_dir)}
        self.fragments: list[Fragment] = [
            f
            for d in self.documents.values()
            for f in split_sections(
                d,
                max_tokens=self.embedder.max_tokens,
                count_tokens=self.embedder.count_tokens,
            )
        ]
        self.fingerprint = self._fingerprint()
        self.collection, self.reindexed = self._sync_collection(force_reindex)
        self.lexical = TfidfIndex([f.text for f in self.fragments])
        self.over_window = self._check_lengths()

    @staticmethod
    def _make_client(config: RagConfig):
        settings = Settings(anonymized_telemetry=False)
        if config.chroma_dir is None:
            return chromadb.EphemeralClient(settings=settings)
        config.chroma_dir.mkdir(parents=True, exist_ok=True)
        return chromadb.PersistentClient(path=str(config.chroma_dir), settings=settings)

    def _fingerprint(self) -> str:
        """Identifica el contenido indexado: modelo, fragmentación y fragmentos.

        Permite detectar un índice persistido que ya no corresponde. El caso más grave es
        el cambio de modelo: si ambos producen vectores de igual dimensión, la consulta no
        falla, pero sus resultados carecen de sentido.
        """
        payload = json.dumps(
            {
                "model": self.embedder.name,
                "chunker": CHUNKER_VERSION,
                "fragments": [[f.id, f.text] for f in self.fragments],
            },
            ensure_ascii=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    def _sync_collection(self, force: bool = False):
        """Reutiliza el índice persistido solo si su huella y su tamaño coinciden."""
        name = self.config.collection
        try:
            collection = self.client.get_collection(name, embedding_function=None)
        except NotFoundError:
            collection = None
        if collection is not None:
            meta = collection.metadata or {}
            if (
                not force
                and meta.get("fingerprint") == self.fingerprint
                and collection.count() == len(self.fragments)
            ):
                return collection, False
            log.info(
                "El corpus, el modelo o la fragmentación cambiaron: se reconstruye el índice '%s'",
                name,
            )
            self.client.delete_collection(name)

        collection = self.client.create_collection(
            name,
            embedding_function=None,  # los vectores se calculan aquí, no en ChromaDB
            configuration={"hnsw": {"space": "cosine"}},  # distancia = 1 - similitud coseno
            metadata={
                "fingerprint": self.fingerprint,
                "model": self.embedder.name,
                "chunker": CHUNKER_VERSION,
            },
        )
        vectors = self.embedder.encode([f.text for f in self.fragments])
        for i in range(0, len(self.fragments), ADD_BATCH):
            batch = self.fragments[i : i + ADD_BATCH]
            collection.add(
                ids=[f.id for f in batch],
                embeddings=vectors[i : i + ADD_BATCH].tolist(),
                documents=[f.text for f in batch],
                metadatas=[self._metadata(f) for f in batch],
            )
        return collection, True

    def _metadata(self, fragment: Fragment) -> dict:
        doc = self.documents[fragment.doc_id]
        meta = {
            "doc_id": fragment.doc_id,
            "section": fragment.section,
            "kind": doc.kind,
            "title": doc.title,
        }
        if doc.date:  # ChromaDB no admite None en los metadatos
            meta["date"] = doc.date
        return meta

    def _check_lengths(self) -> list[dict]:
        """Detecta fragmentos cuyo final queda fuera de la ventana y no influye en la búsqueda."""
        if not self.embedder.max_tokens:
            return []
        over = []
        for f in self.fragments:
            n = self.embedder.count_tokens(f.text)
            if n is not None and n > self.embedder.max_tokens:
                over.append({"fragment": f.id, "tokens": n})
        if over:
            log.warning(
                "%d fragmento(s) superan la ventana de %d tokens del modelo; divide esas secciones: %s",
                len(over),
                self.embedder.max_tokens,
                ", ".join(o["fragment"] for o in over),
            )
        return over

    def rank(self, query: str) -> list[Hit]:
        """Ordena todos los documentos por relevancia, sin aplicar el umbral."""
        with self._lock:
            return self._rank(query)

    def _rank(self, query: str) -> list[Hit]:
        vector = self.embedder.encode([query])[0]
        n = min(self.collection.count(), MAX_CANDIDATES)
        res = self.collection.query(
            query_embeddings=[vector.tolist()],
            n_results=n,
            include=["distances", "metadatas"],
        )
        semantic, semantic_section = {}, {}
        for meta, dist in zip(res["metadatas"][0], res["distances"][0], strict=True):
            doc = meta["doc_id"]
            if doc not in semantic:  # el primero es el mejor: ChromaDB ordena por cercanía
                semantic[doc] = 1.0 - float(dist)
                semantic_section[doc] = meta["section"]

        lexical, lexical_section = {}, {}
        for fragment, score in zip(self.fragments, self.lexical.scores(query), strict=True):
            if fragment.doc_id not in lexical or score > lexical[fragment.doc_id]:
                lexical[fragment.doc_id] = float(score)
                lexical_section[fragment.doc_id] = fragment.section

        hits = []
        for position, (doc_id, score) in enumerate(
            rrf_fuse([lexical, semantic], k=self.config.rrf_k), 1
        ):
            doc = self.documents[doc_id]
            lex = lexical.get(doc_id)
            hits.append(
                Hit(
                    doc_id=doc_id,
                    title=doc.title,
                    kind=doc.kind,
                    date=doc.date,
                    rank=position,
                    rrf_score=round(score, 6),
                    semantic_similarity=_round(semantic.get(doc_id)),
                    lexical_similarity=_round(lex),
                    semantic_section=semantic_section.get(doc_id),
                    lexical_section=lexical_section.get(doc_id) if lex else None,
                    text=doc.text,
                )
            )
        return hits

    def search(self, query: str, top_k: int | None = None) -> SearchResult:
        """Devuelve los documentos más relevantes, separando los que no alcanzan el umbral.

        El umbral se aplica a la similitud semántica porque la puntuación RRF solo refleja
        posiciones: siempre hay un primer resultado, aunque ninguno sea pertinente.
        """
        t0 = time.perf_counter()
        keep, drop = [], []
        for hit in self.rank(query)[: top_k or self.config.top_k]:
            ok = (hit.semantic_similarity or 0.0) >= self.config.threshold
            (keep if ok else drop).append(hit)
        return SearchResult(
            query=query,
            threshold=self.config.threshold,
            relevant=bool(keep),
            results=keep,
            discarded=drop,
            elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
        )

    def status(self) -> dict:
        return {
            "model": self.embedder.name,
            "documents": len(self.documents),
            "documents_by_kind": dict(Counter(d.kind for d in self.documents.values())),
            "fragments": len(self.fragments),
            "collection": self.config.collection,
            "persistent": self.config.chroma_dir is not None,
            "fingerprint": self.fingerprint,
            "reindexed_on_startup": self.reindexed,
            "window_tokens": self.embedder.max_tokens,
            "fragments_over_window": self.over_window,
            "top_k": self.config.top_k,
            "rrf_k": self.config.rrf_k,
            "threshold": self.config.threshold,
            "load_seconds": self.load_seconds,
        }

    @staticmethod
    def _describe(doc, fragments: int) -> dict:
        return {
            "id": doc.id,
            "title": doc.title,
            "kind": doc.kind,
            "date": doc.date,
            "characters": len(doc.text),
            "fragments": fragments,
        }

    def list_documents(self) -> list[dict]:
        with self._lock:
            counts = Counter(f.doc_id for f in self.fragments)
            return [self._describe(d, counts[d.id]) for d in self.documents.values()]

    def get_document(self, doc_id: str) -> dict | None:
        with self._lock:
            doc = self.documents.get(doc_id)
            if doc is None:
                return None
            count = sum(1 for f in self.fragments if f.doc_id == doc_id)
            return {**self._describe(doc, count), "text": doc.text}

    def add_document(self, doc_id: str, text: str) -> None:
        store = DocumentStore(self.config.knowledge_dir)
        with self._lock:
            store.create(doc_id, text)
            self._commit(lambda: store.restore(doc_id, None))

    def update_document(self, doc_id: str, text: str) -> None:
        store = DocumentStore(self.config.knowledge_dir)
        with self._lock:
            previous = store.replace(doc_id, text)
            self._commit(lambda: store.restore(doc_id, previous))

    def delete_document(self, doc_id: str) -> None:
        store = DocumentStore(self.config.knowledge_dir)
        with self._lock:
            previous = store.remove(doc_id)
            self._commit(lambda: store.restore(doc_id, previous))

    def rebuild_index(self) -> None:
        with self._lock:
            self._load_corpus(force_reindex=True)

    def _commit(self, rollback) -> None:
        """Reconstruye los índices tras un cambio y lo revierte si no es posible.

        Garantiza que el disco y los índices describan siempre el mismo corpus.
        """
        try:
            self._load_corpus()
        except Exception:
            rollback()
            self._load_corpus()
            raise
