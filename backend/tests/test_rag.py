"""Pruebas del RAG con embeddings simulados, sin descargar modelos.

Uso, desde la carpeta backend/:
    python -m unittest discover -s tests -v
"""

import hashlib
import logging
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import chromadb
import numpy as np
from chromadb.api.client import SharedSystemClient
from chromadb.config import Settings
from fastapi.testclient import TestClient

from app import main
from app.auth.dependencies import require_user
from app.rag.config import RagConfig
from app.rag.corpus import load_documents, split_sections
from app.rag.fusion import rrf_fuse
from app.rag.knowledge_base import KnowledgeBase
from app.rag.lexical import TfidfIndex

INCIDENT = """INCIDENTE Incidente_010
Fecha: 2026-10-01 10:00
Host origen: attacker

DESCRIPCIÓN
El host contactó 300 puertos distintos con paquetes SYN sin respuesta.

ACCIÓN TOMADA
Se aisló el host en la red de cuarentena durante 30 minutos.

LECCIÓN
Un escaneo masivo de puertos se puede contener de forma autónoma."""

POLICY = """POLÍTICA DE RESPALDOS
Versión 1.0

1. HORARIO
Las copias de seguridad se ejecutan de madrugada hacia el servidor de archivos.

2. VOLUMEN
Una copia de seguridad genera mucho tráfico hacia un único destino y no debe aislarse."""


def setUpModule():
    logging.getLogger("app").setLevel(logging.CRITICAL)  # los errores simulados son intencionados


class FakeEmbedder:
    """Embedder determinista basado en trigramas de caracteres."""

    def __init__(self, name="fake-embedder", max_tokens=None):
        self.name = name
        self.max_tokens = max_tokens
        self.encoded = 0  # textos codificados; revela si hubo reindexación

    def encode(self, texts):
        self.encoded += len(texts)
        out = np.zeros((len(texts), 256))
        for i, text in enumerate(texts):
            t = text.lower()
            for j in range(len(t) - 2):
                out[i, int(hashlib.md5(t[j : j + 3].encode()).hexdigest(), 16) % 256] += 1
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1, norms)

    def count_tokens(self, text):
        return len(text.split())


def write_corpus(folder: Path, files: dict[str, str]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    return folder


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.knowledge = write_corpus(
            self.tmp / "knowledge",
            {"Incidente_010.txt": INCIDENT, "politica_respaldos.txt": POLICY},
        )
        self.chroma = self.tmp / "chroma"

    def tearDown(self):
        SharedSystemClient.clear_system_cache()
        self._tmp.cleanup()

    def config(self, **kw) -> RagConfig:
        return RagConfig(knowledge_dir=self.knowledge, chroma_dir=self.chroma, **kw)

    def restart(self):
        """Simula un reinicio del contenedor y obliga a releer el índice del disco."""
        SharedSystemClient.clear_system_cache()


class CorpusTests(TempDirTest):
    def test_sections_keep_document_title(self):
        docs = {d.id: d for d in load_documents(self.knowledge)}
        frags = split_sections(docs["Incidente_010"])
        self.assertEqual(
            [f.section for f in frags], ["encabezado", "DESCRIPCIÓN", "ACCIÓN TOMADA", "LECCIÓN"]
        )
        self.assertTrue(frags[1].text.startswith("INCIDENTE Incidente_010\nDESCRIPCIÓN"))
        self.assertEqual(docs["Incidente_010"].kind, "incidente")
        self.assertEqual(docs["Incidente_010"].date, "2026-10-01 10:00")
        self.assertEqual(docs["politica_respaldos"].kind, "politica")
        self.assertIsNone(docs["politica_respaldos"].date)

    def test_bom_and_crlf_do_not_change_fragments(self):
        win = self.tmp / "win"
        win.mkdir()
        (win / "Incidente_010.txt").write_bytes(
            b"\xef\xbb\xbf" + INCIDENT.replace("\n", "\r\n").encode("utf-8")
        )
        original = split_sections(load_documents(self.knowledge)[0])
        windows = split_sections(load_documents(win)[0])
        self.assertEqual(original, windows)

    def test_non_utf8_file_is_rejected(self):
        bad = self.tmp / "bad"
        bad.mkdir()
        (bad / "x.txt").write_bytes(INCIDENT.encode("cp1252"))
        with self.assertRaisesRegex(ValueError, "UTF-8"):
            load_documents(bad)

    def test_missing_folder_is_reported(self):
        with self.assertRaises(FileNotFoundError):
            load_documents(self.tmp / "no_existe")


class RagConfigTests(unittest.TestCase):
    def test_defaults_are_valid(self):
        config = RagConfig()
        self.assertEqual(config.top_k, 3)
        self.assertEqual(config.rrf_k, 60)

    def test_invalid_values_are_rejected(self):
        invalid = (
            {"model_name": ""},
            {"collection": "   "},
            {"top_k": 0},
            {"top_k": True},
            {"rrf_k": 0},
            {"rrf_k": 1.5},
            {"threshold": -0.1},
            {"threshold": 1.1},
            {"threshold": float("nan")},
            {"threshold": float("inf")},
        )
        for overrides in invalid:
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValueError):
                    RagConfig(**overrides)

    def test_ephemeral_chroma_is_explicit(self):
        config = RagConfig(chroma_dir=None)
        self.assertIsNone(config.chroma_dir)


class LexicalTests(unittest.TestCase):
    def test_accents_are_ignored_and_no_overlap_scores_zero(self):
        index = TfidfIndex(["DESCRIPCIÓN del escaneo de puertos", "copia de seguridad nocturna"])
        scores = index.scores("descripcion escaneo")
        self.assertGreater(scores[0], 0)
        self.assertEqual(scores[1], 0)


class FusionTests(unittest.TestCase):
    def test_zero_similarity_gets_no_vote(self):
        lexical = {"a": 0.5, "b": 0.0, "c": 0.0}
        semantic = {"a": 0.1, "b": 0.6, "c": 0.7}
        fused = dict(rrf_fuse([lexical, semantic], k=60))
        self.assertAlmostEqual(fused["a"], 1 / 61 + 1 / 63)  # léxico 1.º, semántico 3.º
        self.assertAlmostEqual(fused["c"], 1 / 61)  # solo vota el semántico
        self.assertAlmostEqual(fused["b"], 1 / 62)
        self.assertEqual([d for d, _ in rrf_fuse([lexical, semantic])], ["a", "c", "b"])

    def test_rrf_tie_is_broken_by_combsum(self):
        lexical = {"x": 0.33, "y": 0.17, "z": 0.0}
        semantic = {"y": 0.42, "x": 0.40, "z": 0.30}
        fused = rrf_fuse([lexical, semantic])
        self.assertEqual(fused[0][1], fused[1][1])  # empate exacto en RRF
        self.assertEqual(fused[0][0], "x")  # CombSUM: x 0,92 frente a y 0,76


class KnowledgeBaseTests(TempDirTest):
    def test_search_returns_complete_documents(self):
        kb = KnowledgeBase(self.config(threshold=0.0), embedder=FakeEmbedder())
        result = kb.search("el host contactó cientos de puertos con paquetes SYN sin respuesta")
        top = result.results[0]
        self.assertEqual(top.doc_id, "Incidente_010")
        self.assertEqual(top.text, INCIDENT)  # documento completo, no solo un fragmento
        self.assertIn(
            top.semantic_section, {"DESCRIPCIÓN", "LECCIÓN", "encabezado", "ACCIÓN TOMADA"}
        )
        self.assertTrue(result.relevant)

    def test_threshold_moves_results_to_discarded(self):
        kb = KnowledgeBase(self.config(threshold=0.99), embedder=FakeEmbedder())
        result = kb.search("horario del comedor de la empresa")
        self.assertFalse(result.relevant)
        self.assertEqual(result.results, [])
        self.assertEqual(len(result.discarded), 2)

    def test_reindexes_only_when_corpus_or_model_change(self):
        first = KnowledgeBase(self.config(), embedder=FakeEmbedder())
        self.assertTrue(first.reindexed)
        self.restart()

        embedder = FakeEmbedder()
        second = KnowledgeBase(self.config(), embedder=embedder)
        self.assertFalse(second.reindexed)
        self.assertEqual(embedder.encoded, 0)  # no recalculó ningún vector
        self.restart()

        (self.knowledge / "Incidente_010.txt").write_text(
            INCIDENT + "\nNota agregada.", encoding="utf-8"
        )
        self.assertTrue(KnowledgeBase(self.config(), embedder=FakeEmbedder()).reindexed)
        self.restart()

        other_model = KnowledgeBase(self.config(), embedder=FakeEmbedder(name="otro-modelo"))
        self.assertTrue(other_model.reindexed)

    def test_rebuilds_collection_left_by_prueba_chroma(self):
        # Una colección sin huella, creada por otra herramienta, no puede reutilizarse.
        client = chromadb.PersistentClient(
            path=str(self.chroma), settings=Settings(anonymized_telemetry=False)
        )
        old = client.get_or_create_collection(name="conocimiento")
        old.add(
            ids=["Incidente_001"],
            embeddings=[[0.1] * 384],
            documents=["viejo"],
            metadatas=[{"documento": "x"}],
        )
        self.restart()

        kb = KnowledgeBase(self.config(threshold=0.0), embedder=FakeEmbedder())
        self.assertTrue(kb.reindexed)
        self.assertEqual(kb.collection.count(), len(kb.fragments))
        self.assertEqual(
            kb.search("copia de seguridad de madrugada").results[0].doc_id, "politica_respaldos"
        )

    def test_long_sections_are_split_to_fit_the_window(self):
        embedder = FakeEmbedder(max_tokens=8)
        kb = KnowledgeBase(self.config(), embedder=embedder)
        self.assertEqual(kb.over_window, [])
        self.assertTrue(any("(parte " in fragment.section for fragment in kb.fragments))
        for fragment in kb.fragments:
            with self.subTest(fragment=fragment.id):
                self.assertLessEqual(embedder.count_tokens(fragment.text), 8)

    def test_fragments_that_cannot_fit_the_window_are_reported(self):
        # El título se repite en cada fragmento: con dos tokens de ventana, añadir una
        # sola palabra del contenido ya la excede y dividir más no lo resuelve.
        kb = KnowledgeBase(self.config(), embedder=FakeEmbedder(max_tokens=2))
        reported = {item["fragment"]: item["tokens"] for item in kb.over_window}
        self.assertEqual(reported["Incidente_010#1.0"], 3)
        self.assertEqual(kb.status()["fragments_over_window"], kb.over_window)

    def test_long_sections_are_split_without_losing_document_context(self):
        kb = KnowledgeBase(self.config(), embedder=FakeEmbedder(max_tokens=8))
        description_parts = [
            fragment
            for fragment in kb.fragments
            if fragment.doc_id == "Incidente_010" and "DESCRIPCIÓN" in fragment.section
        ]
        self.assertGreater(len(description_parts), 1)
        self.assertTrue(all(part.text for part in description_parts))
        self.assertEqual(
            [part.id for part in description_parts],
            ["Incidente_010#1.0", "Incidente_010#1.1"],
        )


class ApiTests(TempDirTest):
    def setUp(self):
        # La entrada de los sensores necesita certificados; tiene sus propias pruebas.
        sensors = mock.patch.object(main, "build_sensor_server")
        sensors.start()
        self.addCleanup(sensors.stop)
        super().setUp()
        main.app.dependency_overrides[require_user] = lambda: None
        self.addCleanup(main.app.dependency_overrides.pop, require_user, None)

    def test_queries_require_a_session(self):
        main.app.dependency_overrides.pop(require_user)
        with mock.patch.object(main, "build_knowledge_base", return_value=mock.Mock()):
            with TestClient(main.app) as client:
                self.assertEqual(client.get("/rag/status").status_code, 401)
                self.assertEqual(
                    client.post("/rag/query", json={"text": "escaneo"}).status_code, 401
                )

    def test_endpoints(self):
        kb = KnowledgeBase(self.config(threshold=0.0), embedder=FakeEmbedder())
        with mock.patch.object(main, "build_knowledge_base", return_value=kb):
            with TestClient(main.app) as client:
                self.assertEqual(client.get("/health").json(), {"status": "ok"})
                status = client.get("/rag/status").json()
                self.assertTrue(status["available"])
                self.assertEqual(status["documents"], 2)
                r = client.post(
                    "/rag/query", json={"text": "escaneo de puertos con SYN", "top_k": 1}
                )
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.json()["results"][0]["doc_id"], "Incidente_010")
                self.assertEqual(client.post("/rag/query", json={"text": "ab"}).status_code, 422)

    def test_backend_survives_rag_failure(self):
        with mock.patch.object(
            main, "build_knowledge_base", side_effect=RuntimeError("falta el modelo")
        ):
            with TestClient(main.app) as client:
                self.assertEqual(client.get("/health").status_code, 200)
                r = client.post("/rag/query", json={"text": "escaneo de puertos"})
                self.assertEqual(r.status_code, 503)
                self.assertEqual(r.json()["detail"], "RAG no disponible temporalmente")
                self.assertFalse(client.get("/rag/status").json()["available"])

    def test_blank_query_is_rejected(self):
        with mock.patch.object(main, "build_knowledge_base", return_value=mock.Mock()):
            with TestClient(main.app) as client:
                self.assertEqual(
                    client.post("/rag/query", json={"text": "   "}).status_code,
                    422,
                )


if __name__ == "__main__":
    unittest.main()
