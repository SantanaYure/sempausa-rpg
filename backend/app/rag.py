from __future__ import annotations

from time import perf_counter
from typing import Any
from uuid import UUID

from app.config import Settings
from app.gemini import GeminiService
from app.supabase_rest import SupabaseRest

NOT_FOUND_TEXT = "Não encontrei uma resposta para isso nos materiais desta mesa."


class RagService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.gemini = GeminiService(settings)

    async def answer(
        self,
        db: SupabaseRest,
        campaign_id: UUID,
        user_id: UUID,
        question: str,
    ) -> dict[str, Any]:
        started = perf_counter()
        campaigns = await db.table(
            "GET",
            "campaigns",
            params={"select": "system_name,edition", "id": f"eq.{campaign_id}", "limit": "1"},
        )
        if not campaigns:
            raise ValueError("Mesa não encontrada.")
        campaign = campaigns[0]
        if not campaign.get("system_name") or not campaign.get("edition"):
            raise ValueError("Confirme o sistema e a edição antes de fazer consultas.")

        query_vector = (await self.gemini.embed([question], "RETRIEVAL_QUERY"))[0]
        matches = await db.rpc(
            "hybrid_search_chunks",
            {
                "p_campaign_id": str(campaign_id),
                "p_query": question,
                "p_query_embedding": query_vector,
                "p_match_count": self.settings.chunks_per_search,
            },
        )
        evidence = [
            {
                "id": str(row["chunk_id"]),
                "text": row["content"][:5000],
            }
            for row in matches
        ]

        model_result = await self.gemini.answer(question, evidence) if evidence else {
            "found": False,
            "answer": "",
            "evidence_ids": [],
        }
        evidence_by_id = {str(row["chunk_id"]): row for row in matches}
        cited_ids = list(dict.fromkeys(
            item for item in model_result["evidence_ids"] if item in evidence_by_id
        ))
        citation_validation_failed = bool(
            model_result["found"] and model_result["answer"] and not cited_ids
        )
        found = bool(model_result["found"] and model_result["answer"] and cited_ids)
        citations: list[dict[str, Any]] = []
        if found:
            seen_pages: set[tuple[str, int]] = set()
            for chunk_id in cited_ids:
                row = evidence_by_id[chunk_id]
                key = (str(row["document_id"]), int(row["page_number"]))
                if key in seen_pages:
                    continue
                seen_pages.add(key)
                citations.append(
                    {
                        "document_id": str(row["document_id"]),
                        "file_name": row["file_name"],
                        "page_number": int(row["page_number"]),
                        "chunk_id": chunk_id,
                    }
                )
        latency_ms = int((perf_counter() - started) * 1000)
        answer = model_result["answer"] if found else NOT_FOUND_TEXT
        history_rows = await db.table(
            "POST",
            "search_history",
            body={
                "campaign_id": str(campaign_id),
                "user_id": str(user_id),
                "question": question,
                "answer": answer,
                "is_not_found": not found,
                "citation_validation_failed": citation_validation_failed,
                "citations": citations,
                "generation_model": self.settings.generation_model,
                "latency_ms": latency_ms,
            },
            prefer="return=representation",
        )
        history_id = history_rows[0]["id"] if history_rows else None
        return {
            "history_id": history_id,
            "answer": answer,
            "is_not_found": not found,
            "citation_validation_failed": citation_validation_failed,
            "citations": citations,
            "latency_ms": latency_ms,
        }

