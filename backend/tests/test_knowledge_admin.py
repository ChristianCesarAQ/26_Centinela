"""Pruebas de la administración de la base de conocimiento y de su API.

Uso, desde la carpeta backend/:
    python -m unittest discover -s tests -v
"""

import logging
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app import main
from app.auth.dependencies import require_admin_csrf, require_user
from app.rag.knowledge_base import KnowledgeBase
from app.rag.store import DocumentExists, DocumentNotFound, InvalidDocument, LastDocument
from tests.test_rag import INCIDENT, FakeEmbedder, TempDirTest

NEW_DOC = """INCIDENTE Incidente_020
Fecha: 2026-11-01 09:00

DESCRIPCIÓN
Un host barrió una subred completa con paquetes ICMP."""


def setUpModule():
    logging.getLogger("app").setLevel(logging.CRITICAL)


class FlakyEmbedder(FakeEmbedder):
    """Embedder que falla en las próximas ``fail_times`` codificaciones."""

    def __init__(self):
        super().__init__()
        self.fail_times = 0

    def encode(self, texts):
        if self.fail_times:
            self.fail_times -= 1
            raise RuntimeError("fallo simulado del modelo")
        return super().encode(texts)


class KnowledgeAdminTests(TempDirTest):
    def make_kb(self, embedder=None):
        return KnowledgeBase(self.config(threshold=0.0), embedder=embedder or FakeEmbedder())

    def test_add_makes_document_searchable(self):
        kb = self.make_kb()
        kb.add_document("Incidente_020", NEW_DOC)
        self.assertEqual(kb.get_document("Incidente_020")["kind"], "incidente")
        self.assertTrue((self.knowledge / "Incidente_020.txt").exists())
        result = kb.search("subred completa con paquetes ICMP")
        self.assertEqual(result.results[0].doc_id, "Incidente_020")

    def test_add_duplicate_is_rejected(self):
        kb = self.make_kb()
        with self.assertRaises(DocumentExists):
            kb.add_document("Incidente_010", NEW_DOC)

    def test_invalid_ids_are_rejected(self):
        kb = self.make_kb()
        for bad in ("../fuera", "con espacio", "a/b", "", "x" * 65):
            with self.subTest(doc_id=bad):
                with self.assertRaises(InvalidDocument):
                    kb.add_document(bad, NEW_DOC)

    def test_empty_text_is_rejected(self):
        kb = self.make_kb()
        with self.assertRaises(InvalidDocument):
            kb.add_document("Incidente_021", "   \n ")

    def test_update_changes_content_and_reindexes(self):
        embedder = FakeEmbedder()
        kb = self.make_kb(embedder)
        before = embedder.encoded
        kb.update_document("Incidente_010", NEW_DOC)
        self.assertIn("ICMP", kb.get_document("Incidente_010")["text"])
        self.assertGreater(embedder.encoded, before)

    def test_update_missing_document(self):
        kb = self.make_kb()
        with self.assertRaises(DocumentNotFound):
            kb.update_document("no_existe", NEW_DOC)

    def test_delete_removes_file_and_document(self):
        kb = self.make_kb()
        kb.delete_document("politica_respaldos")
        self.assertIsNone(kb.get_document("politica_respaldos"))
        self.assertFalse((self.knowledge / "politica_respaldos.txt").exists())

    def test_last_document_cannot_be_deleted(self):
        kb = self.make_kb()
        kb.delete_document("politica_respaldos")
        with self.assertRaises(LastDocument):
            kb.delete_document("Incidente_010")
        self.assertTrue((self.knowledge / "Incidente_010.txt").exists())

    def test_failed_reindex_rolls_back_file_and_index(self):
        embedder = FlakyEmbedder()
        kb = self.make_kb(embedder)
        embedder.fail_times = 1
        with self.assertRaises(RuntimeError):
            kb.add_document("Incidente_020", NEW_DOC)
        self.assertFalse((self.knowledge / "Incidente_020.txt").exists())
        ids = {d["id"] for d in kb.list_documents()}
        self.assertEqual(ids, {"Incidente_010", "politica_respaldos"})

    def test_failed_update_restores_previous_text(self):
        embedder = FlakyEmbedder()
        kb = self.make_kb(embedder)
        embedder.fail_times = 1
        with self.assertRaises(RuntimeError):
            kb.update_document("Incidente_010", NEW_DOC)
        self.assertEqual(kb.get_document("Incidente_010")["text"], INCIDENT)

    def test_rebuild_index_forces_reindex(self):
        embedder = FakeEmbedder()
        kb = self.make_kb(embedder)
        before = embedder.encoded
        kb.rebuild_index()
        self.assertGreater(embedder.encoded, before)


class KnowledgeApiTests(TempDirTest):
    def setUp(self):
        # La entrada de los sensores necesita certificados; tiene sus propias pruebas.
        sensors = mock.patch.object(main, "build_sensor_server")
        sensors.start()
        self.addCleanup(sensors.stop)
        super().setUp()
        self.kb = KnowledgeBase(self.config(threshold=0.0), embedder=FakeEmbedder())
        patcher = mock.patch.object(main, "build_knowledge_base", return_value=self.kb)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(main.app.dependency_overrides.clear)

    def authenticated(self):
        # Las rutas usan estas dependencias como control de acceso e ignoran su valor.
        main.app.dependency_overrides[require_user] = lambda: None
        main.app.dependency_overrides[require_admin_csrf] = lambda: None
        return TestClient(main.app)

    def test_requires_session(self):
        with TestClient(main.app) as client:
            body = {"id": "x", "text": "texto"}
            self.assertEqual(client.get("/knowledge/documents").status_code, 401)
            self.assertEqual(client.post("/knowledge/documents", json=body).status_code, 401)
            self.assertEqual(client.delete("/knowledge/documents/Incidente_010").status_code, 401)
            self.assertEqual(client.post("/knowledge/reindex").status_code, 401)

    def test_list_and_get(self):
        with self.authenticated() as client:
            self.assertEqual(client.get("/knowledge/documents").json()["total"], 2)
            detail = client.get("/knowledge/documents/Incidente_010")
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(detail.json()["text"], INCIDENT)
            self.assertEqual(client.get("/knowledge/documents/no_existe").status_code, 404)

    def test_create_update_delete_cycle(self):
        with self.authenticated() as client:
            body = {"id": "Incidente_020", "text": NEW_DOC}
            created = client.post("/knowledge/documents", json=body)
            self.assertEqual(created.status_code, 201)
            self.assertEqual(created.json()["kind"], "incidente")
            self.assertEqual(client.post("/knowledge/documents", json=body).status_code, 409)

            updated = client.put(
                "/knowledge/documents/Incidente_020", json={"text": NEW_DOC + "\nNota."}
            )
            self.assertEqual(updated.status_code, 200)
            self.assertIn("Nota.", updated.json()["text"])
            missing = client.put("/knowledge/documents/no_existe", json={"text": NEW_DOC})
            self.assertEqual(missing.status_code, 404)

            self.assertEqual(client.delete("/knowledge/documents/Incidente_020").status_code, 204)
            self.assertEqual(client.delete("/knowledge/documents/Incidente_020").status_code, 404)

    def test_validation_errors(self):
        with self.authenticated() as client:
            bad_id = client.post("/knowledge/documents", json={"id": "../x", "text": NEW_DOC})
            self.assertEqual(bad_id.status_code, 422)
            extra = client.post(
                "/knowledge/documents", json={"id": "a", "text": NEW_DOC, "kind": "x"}
            )
            self.assertEqual(extra.status_code, 422)
            empty = client.put("/knowledge/documents/Incidente_010", json={"text": ""})
            self.assertEqual(empty.status_code, 422)

    def test_last_document_returns_409(self):
        with self.authenticated() as client:
            self.assertEqual(
                client.delete("/knowledge/documents/politica_respaldos").status_code, 204
            )
            self.assertEqual(client.delete("/knowledge/documents/Incidente_010").status_code, 409)

    def test_reindex_returns_status(self):
        with self.authenticated() as client:
            response = client.post("/knowledge/reindex")
            self.assertEqual(response.status_code, 200)
            self.assertIn("threshold", response.json())

    def test_rag_unavailable_returns_503(self):
        with mock.patch.object(main, "build_knowledge_base", side_effect=RuntimeError("x")):
            with self.authenticated() as client:
                self.assertEqual(client.get("/knowledge/documents").status_code, 503)


if __name__ == "__main__":
    unittest.main()
