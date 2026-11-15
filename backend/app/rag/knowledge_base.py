"""Base de conocimiento de Centinela-IA: búsqueda híbrida semántica + léxica.

Flujo de una consulta (decidido con la evaluación de rag_eval/):
  1. Se busca por fragmentos (secciones) en dos índices:
       - semántico: Chroma con distancia coseno y el modelo multilingüe;
       - léxico: TF-IDF sobre los mismos fragmentos.
  2. Cada documento toma la similitud de su mejor fragmento en cada índice.
  3. Los dos rankings de documentos se fusionan con RRF (ver fusion.py).
  4. Se devuelven los top_k documentos COMPLETOS: se busca por secciones pequeñas,
     pero el agente recibe el incidente o la política entera. Así, si la búsqueda
     elige una sección equivocada de un documento correcto, el agente igual ve la
     sección que importa.
  5. Se descartan los documentos cuya similitud semántica no llega al umbral.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Protocol

import numpy as np

from .config import RagConfig
from .corpus import CHUNKER_VERSION, Fragment, load_documents, split_sections
from .fusion import rrf_fuse
from .lexical import TfidfIndex
from .store import DocumentStore

os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")  # antes de importar chromadb

import chromadb  # noqa: E402
from chromadb.config import Settings  # noqa: E402
from chromadb.errors import NotFoundError  # noqa: E402

log = logging.getLogger(__name__)

MAX_CANDIDATES = 200  # fragmentos que se piden a Chroma por consulta
ADD_BATCH = 1000      # fragmentos por llamada a Chroma al indexar


class Embedder(Protocol):
    name: str
    max_tokens: int | None

    def encode(self, texts: list[str]) -> np.ndarray:
        """Vectores normalizados, uno por texto."""

    def count_tokens(self, text: str) -> int | None: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer  # import diferido: carga PyTorch

        try:
            from transformers.utils import logging as hf_logging

            hf_logging.set_verbosity_error()
        except Exception:
            pass
        self.name = model_name
        self.model = SentenceTransformer(model_name, device="cpu")
        self.max_tokens = self.model.max_seq_length

    def encode(self, texts: list[str]) -> np.ndarray:
        # prompt="" evita que el modelo aplique un prefijo configurado por defecto.
        return self.model.encode(
            list(texts), prompt="", batch_size=16, normalize_embeddings=True,
            convert_to_numpy=True, show_progress_bar=False,
        )

    def count_tokens(self, text: str) -> int | None:
        try:
            return len(self.model.tokenizer(text, add_special_tokens=True, truncation=False)["input_ids"])
        except Exception:
            return None


@dataclass
class Hit:
    doc_id: str
    title: str
    kind: str
    date: str | None
    rank: int
    rrf_score: float
    semantic_similarity: float | None
    lexical_similarity: float | None
    semantic_section: str | None   # sección más parecida según el modelo
    lexical_section: str | None    # sección con más palabras en común (None si no hay ninguna)
    text: str                      # documento completo


@dataclass
class SearchResult:
    query: str
    threshold: float
    relevant: bool          # hay al menos un documento sobre el umbral
    results: list[Hit]      # documentos que se le pasan al agente
    discarded: list[Hit]    # top_k que no llegaron al umbral (para transparencia)
    elapsed_ms: float

    def to_dict(self) -> dict:
        return asdict(self)


def _round(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


class KnowledgeBase:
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
            len(self.documents), len(self.fragments), self.embedder.name,
            "índice reconstruido" if self.reindexed else "índice reutilizado", self.load_seconds,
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

    # ---------------------------------------------------------------- índice
    @staticmethod
    def _make_client(config: RagConfig):
        settings = Settings(anonymized_telemetry=False)
        if config.chroma_dir is None:
            return chromadb.EphemeralClient(settings=settings)
        config.chroma_dir.mkdir(parents=True, exist_ok=True)
        return chromadb.PersistentClient(path=str(config.chroma_dir), settings=settings)

    def _fingerprint(self) -> str:
        """Huella del contenido indexado: modelo + forma de fragmentar + fragmentos.

        Si cambia cualquiera de los tres, el índice guardado ya no sirve. En
        particular, consultar con un modelo distinto al que indexó no da error
        (todos producen vectores de 384 dimensiones) pero devuelve resultados
        sin sentido: la huella lo impide.
        """
        payload = json.dumps(
            {"model": self.embedder.name, "chunker": CHUNKER_VERSION,
             "fragments": [[f.id, f.text] for f in self.fragments]},
            ensure_ascii=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    def _sync_collection(self, force: bool = False):
        """Reutiliza el índice guardado si coincide la huella; si no, lo reconstruye."""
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
            log.info("El corpus, el modelo o la fragmentación cambiaron: se reconstruye el índice '%s'", name)
            self.client.delete_collection(name)

        collection = self.client.create_collection(
            name,
            embedding_function=None,  # los vectores los calcula este módulo, no Chroma
            configuration={"hnsw": {"space": "cosine"}},  # distancia = 1 - similitud coseno
            metadata={"fingerprint": self.fingerprint, "model": self.embedder.name, "chunker": CHUNKER_VERSION},
        )
        vectors = self.embedder.encode([f.text for f in self.fragments])
        for i in range(0, len(self.fragments), ADD_BATCH):
            batch = self.fragments[i:i + ADD_BATCH]
            collection.add(
                ids=[f.id for f in batch],
                embeddings=vectors[i:i + ADD_BATCH].tolist(),
                documents=[f.text for f in batch],
                metadatas=[self._metadata(f) for f in batch],
            )
        return collection, True

    def _metadata(self, fragment: Fragment) -> dict:
        doc = self.documents[fragment.doc_id]
        meta = {"doc_id": fragment.doc_id, "section": fragment.section, "kind": doc.kind, "title": doc.title}
        if doc.date:  # Chroma no acepta None en los metadatos
            meta["date"] = doc.date
        return meta

    def _check_lengths(self) -> list[dict]:
        """Fragmentos más largos que la ventana del modelo: su final no influye en la búsqueda."""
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
                len(over), self.embedder.max_tokens, ", ".join(o["fragment"] for o in over),
            )
        return over

    # ---------------------------------------------------------------- búsqueda
    def rank(self, query: str) -> list[Hit]:
        with self._lock:
            return self._rank(query)

    def _rank(self, query: str) -> list[Hit]:
        """Ranking híbrido de TODOS los documentos para la consulta."""
        vector = self.embedder.encode([query])[0]
        n = min(self.collection.count(), MAX_CANDIDATES)
        res = self.collection.query(
            query_embeddings=[vector.tolist()], n_results=n, include=["distances", "metadatas"],
        )
        semantic, semantic_section = {}, {}
        for meta, dist in zip(res["metadatas"][0], res["distances"][0]):
            doc = meta["doc_id"]
            if doc not in semantic:  # Chroma devuelve del más parecido al menos parecido
                semantic[doc] = 1.0 - float(dist)
                semantic_section[doc] = meta["section"]

        lexical, lexical_section = {}, {}
        for fragment, score in zip(self.fragments, self.lexical.scores(query)):
            if fragment.doc_id not in lexical or score > lexical[fragment.doc_id]:
                lexical[fragment.doc_id] = float(score)
                lexical_section[fragment.doc_id] = fragment.section

        hits = []
        for position, (doc_id, score) in enumerate(rrf_fuse([lexical, semantic], k=self.config.rrf_k), 1):
            doc = self.documents[doc_id]
            lex = lexical.get(doc_id)
            hits.append(Hit(
                doc_id=doc_id, title=doc.title, kind=doc.kind, date=doc.date, rank=position,
                rrf_score=round(score, 6),
                semantic_similarity=_round(semantic.get(doc_id)),
                lexical_similarity=_round(lex),
                semantic_section=semantic_section.get(doc_id),
                lexical_section=lexical_section.get(doc_id) if lex else None,
                text=doc.text,
            ))
        return hits

    def search(self, query: str, top_k: int | None = None) -> SearchResult:
        """Los top_k documentos para el agente, separando los que no llegan al umbral."""
        t0 = time.perf_counter()
        keep, drop = [], []
        for hit in self.rank(query)[: top_k or self.config.top_k]:
            ok = (hit.semantic_similarity or 0.0) >= self.config.threshold
            (keep if ok else drop).append(hit)
        return SearchResult(
            query=query, threshold=self.config.threshold, relevant=bool(keep),
            results=keep, discarded=drop, elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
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
            "id": doc.id, "title": doc.title, "kind": doc.kind, "date": doc.date,
            "characters": len(doc.text), "fragments": fragments,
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
        """Reindexa tras el cambio; si falla, lo deshace en disco y recarga el estado anterior."""
        try:
            self._load_corpus()
        except Exception:
            rollback()
            self._load_corpus()
            raise
