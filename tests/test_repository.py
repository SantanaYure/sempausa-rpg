from __future__ import annotations

import inspect
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from backend.rag_core import ExtractedChunk
from backend.repository import HYBRID_RRF_SQL, PostgresRepository, SqliteRepository
from backend.schemas import DocumentStatus


class TestRepository(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "test.sqlite3"
        self.repo = SqliteRepository(self.db_path)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_cleanup_inactive_workspaces_ttl_and_cascade(self) -> None:
        old_ws = self.repo.create_workspace("Mesa Antiga")
        active_ws = self.repo.create_workspace("Mesa Ativa")

        doc = self.repo.create_document(
            workspace_id=old_ws.id,
            file_name="livro.md",
            file_ext="md",
            file_size_bytes=128,
            file_hash="a" * 64,
        )
        self.repo.replace_document_chunks(
            workspace_id=old_ws.id,
            document_id=doc.id,
            chunks=[
                ExtractedChunk(
                    file_name="livro.md",
                    page_number=1,
                    section_title="Combate",
                    chunk_index=0,
                    has_table=False,
                    token_count=10,
                    content="Regra de agarrar.",
                )
            ],
            embeddings=np.ones((1, 4), dtype=np.float32),
        )
        self.repo.update_document_status(doc.id, DocumentStatus.READY, page_count=1, chunk_count=1)

        # Retroage last_active_at do workspace antigo para 45 dias atrás
        old_ts = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
        with self.repo._connect() as conn:
            conn.execute(
                "UPDATE workspaces SET last_active_at = ? WHERE id = ?",
                (old_ts, str(old_ws.id)),
            )
            conn.commit()

        removed = self.repo.cleanup_inactive_workspaces(max_age_days=30)
        self.assertEqual(removed, 1)
        self.assertFalse(self.repo.workspace_exists(old_ws.id))
        self.assertTrue(self.repo.workspace_exists(active_ws.id))
        self.assertEqual(self.repo.list_documents(old_ws.id), [])

    def test_hybrid_search_vector_and_lexical_fallback(self) -> None:
        ws = self.repo.create_workspace("Mesa Teste")
        doc1 = self.repo.create_document(ws.id, "basico.pdf", "pdf", 1000, "1" * 64)
        doc2 = self.repo.create_document(ws.id, "casa.md", "md", 500, "2" * 64)

        self.repo.replace_document_chunks(
            ws.id,
            doc1.id,
            [
                ExtractedChunk(
                    file_name="basico.pdf",
                    page_number=234,
                    section_title="Manobras de Combate",
                    chunk_index=0,
                    has_table=False,
                    token_count=20,
                    content="Agarrar: faça uma manobra de combate contra o alvo.",
                )
            ],
            np.asarray([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32),
        )
        self.repo.update_document_status(doc1.id, DocumentStatus.READY, page_count=300, chunk_count=1)

        self.repo.replace_document_chunks(
            ws.id,
            doc2.id,
            [
                ExtractedChunk(
                    file_name="casa.md",
                    page_number=1,
                    section_title="Regra da Casa",
                    chunk_index=0,
                    has_table=False,
                    token_count=15,
                    content="Dano de queda usa 1d10 por 3 metros.",
                )
            ],
            np.asarray([[0.0, 1.0, 0.0, 0.0]], dtype=np.float32),
        )
        self.repo.update_document_status(doc2.id, DocumentStatus.READY, page_count=1, chunk_count=1)

        # Busca híbrida (vetorial + lexical)
        hits = self.repo.hybrid_search(
            workspace_id=ws.id,
            query_embedding=np.asarray([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
            query_text="como funciona agarrar",
            document_ids=None,
            rrf_k=60,
            candidate_limit=10,
            final_limit=5,
        )
        self.assertEqual(hits[0].file_name, "basico.pdf")
        self.assertEqual(hits[0].page_number, 234)

        # Filtro por documento específico
        filtered = self.repo.hybrid_search(
            workspace_id=ws.id,
            query_embedding=None,
            query_text="dano de queda",
            document_ids=[doc2.id],
            rrf_k=60,
            candidate_limit=10,
            final_limit=5,
        )
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].document_id, doc2.id)

    def test_update_document_status_invalidates_only_target_workspace_cache(self) -> None:
        ws1 = self.repo.create_workspace("WS1")
        ws2 = self.repo.create_workspace("WS2")
        d1 = self.repo.create_document(ws1.id, "a.md", "md", 10, "a" * 64)
        d2 = self.repo.create_document(ws2.id, "b.md", "md", 10, "b" * 64)

        self.repo.replace_document_chunks(
            ws1.id,
            d1.id,
            [ExtractedChunk("a.md", 1, "S1", 0, False, 5, "texto alpha")],
            np.asarray([[1.0, 0.0]], dtype=np.float32),
        )
        self.repo.update_document_status(d1.id, DocumentStatus.READY, 1, 1)

        self.repo.replace_document_chunks(
            ws2.id,
            d2.id,
            [ExtractedChunk("b.md", 1, "S2", 0, False, 5, "texto beta")],
            np.asarray([[0.0, 1.0]], dtype=np.float32),
        )
        self.repo.update_document_status(d2.id, DocumentStatus.READY, 1, 1)

        # Popula ambos caches
        self.repo.hybrid_search(ws1.id, None, "alpha", None, 60, 10, 5)
        self.repo.hybrid_search(ws2.id, None, "beta", None, 60, 10, 5)
        self.assertIn(str(ws1.id), self.repo._search_cache)
        self.assertIn(str(ws2.id), self.repo._search_cache)

        # Atualizar d1 só deve invalidar cache de ws1
        self.repo.update_document_status(d1.id, DocumentStatus.READY, 1, 1)
        self.assertNotIn(str(ws1.id), self.repo._search_cache)
        self.assertIn(str(ws2.id), self.repo._search_cache)

    def test_postgres_queries_use_tsv_column(self) -> None:
        source = inspect.getsource(PostgresRepository.hybrid_search)
        self.assertNotIn("fts_vector", source)
        self.assertIn("c.tsv", source)
        self.assertIn("c.tsv", HYBRID_RRF_SQL)


if __name__ == "__main__":
    unittest.main()
