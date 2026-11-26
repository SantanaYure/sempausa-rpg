from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.config import Settings
from backend.rag_core import DocumentParseError
from backend.repository import SqliteRepository
from backend.schemas import DocumentStatus, ProcessingStage
from backend.service import RagService, StageTracker


def _parse_sse_events(chunks: list[str]) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for raw in chunks:
        event_name = ""
        data_line = ""
        for line in raw.strip().splitlines():
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_line = line[5:].strip()
        if event_name and data_line:
            events.append((event_name, json.loads(data_line)))
    return events


class TestRagService(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "svc.sqlite3"
        self.repo = SqliteRepository(self.db_path)
        self.settings = Settings(
            gemini_api_key="test-key",
            groq_api_key="",
            sqlite_db_path=self.db_path,
        )
        self.service = RagService(repo=self.repo, settings=self.settings)

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_stream_chat_short_circuit_refusal_when_no_chunks(self) -> None:
        ws = self.repo.create_workspace("Mesa Vazia")
        with patch.object(self.service, "_embed_query_fast", return_value=None):
            raw_events = list(
                self.service.stream_chat(
                    workspace_id=ws.id,
                    question="Como funciona magia proibida?",
                    document_ids=None,
                )
            )
        events = _parse_sse_events(raw_events)
        self.assertEqual([e[0] for e in events], ["token", "sources", "done"])
        self.assertIn("Não encontrei essa regra", events[0][1]["text"])
        self.assertFalse(events[1][1]["grounded"])
        self.assertEqual(events[1][1]["sources"], [])

    def test_stream_chat_document_parse_error_emits_error_and_done(self) -> None:
        ws = self.repo.create_workspace("Mesa Erro")
        with patch.object(
            self.service,
            "_embed_query_fast",
            side_effect=DocumentParseError("GEMINI_API_KEY_MISSING", "Chave ausente."),
        ):
            raw_events = list(
                self.service.stream_chat(
                    workspace_id=ws.id,
                    question="Como funciona agarrar?",
                    document_ids=None,
                )
            )
        events = _parse_sse_events(raw_events)
        self.assertEqual([e[0] for e in events], ["error", "done"])
        self.assertEqual(events[0][1]["code"], "GEMINI_API_KEY_MISSING")

    def test_stage_tracker_fallback_states(self) -> None:
        tracker = StageTracker()
        ws = self.repo.create_workspace("Mesa")
        doc = self.repo.create_document(ws.id, "a.md", "md", 10, "c" * 64)
        self.assertEqual(
            tracker.get(doc.id, DocumentStatus.READY), ProcessingStage.COMPLETED
        )
        self.assertEqual(
            tracker.get(doc.id, DocumentStatus.ERROR), ProcessingStage.FAILED
        )
        tracker.set(doc.id, ProcessingStage.EMBEDDING, progress_percent=80)
        self.assertEqual(
            tracker.get_state(doc.id, DocumentStatus.PROCESSING).progress_percent, 80
        )


if __name__ == "__main__":
    unittest.main()
