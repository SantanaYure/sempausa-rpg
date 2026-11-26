from __future__ import annotations

import unittest

from backend.rag_core import (
    BM25Index,
    LayoutElement,
    PageContent,
    _ThinkTagFilter,
    _sort_elements_multicolumn,
    chunk_pages,
    clean_hyphenation,
    normalize_file_ext,
    stream_groq_chat,
    table_rows_to_markdown,
)


class TestRagCore(unittest.TestCase):
    def test_normalize_file_ext(self) -> None:
        self.assertEqual(normalize_file_ext("Livro.PDF"), "pdf")
        self.assertEqual(normalize_file_ext("regras.HTM"), "html")
        self.assertEqual(normalize_file_ext("casa.md"), "md")
        self.assertEqual(normalize_file_ext("ficha.docx"), "docx")
        self.assertEqual(normalize_file_ext("notas.txt"), "txt")
        self.assertIsNone(normalize_file_ext("antigo.doc"))
        self.assertIsNone(normalize_file_ext("imagem.png"))

    def test_clean_hyphenation(self) -> None:
        self.assertEqual(clean_hyphenation("ata-\nque furtivo"), "ataque furtivo")
        self.assertEqual(clean_hyphenation("item:\n- espada"), "item:\n- espada")

    def test_table_rows_to_markdown(self) -> None:
        md = table_rows_to_markdown(
            [
                ["Arma", "Dano", "Crítico"],
                ["Espada Longa", "1d8 | corte", "19"],
                ["Adaga", "1d4"],
            ]
        )
        lines = md.splitlines()
        self.assertEqual(lines[0], "| Arma | Dano | Crítico |")
        self.assertEqual(lines[1], "| --- | --- | --- |")
        self.assertIn("1d8 \\| corte", lines[2])
        self.assertEqual(lines[3], "| Adaga | 1d4 |  |")
        self.assertEqual(table_rows_to_markdown([["Só 1 linha", "X"]]), "")

    def test_sort_elements_multicolumn_preserves_reading_order(self) -> None:
        # Página largura 600: título full-width no topo, depois 2 colunas abaixo
        elements = [
            LayoutElement(320, 100, 560, 150, "Coluna Direita 1"),
            LayoutElement(40, 20, 560, 60, "## Título Full"),
            LayoutElement(40, 160, 280, 220, "Coluna Esquerda 2"),
            LayoutElement(40, 100, 280, 150, "Coluna Esquerda 1"),
            LayoutElement(320, 160, 560, 220, "Coluna Direita 2"),
        ]
        ordered = _sort_elements_multicolumn(elements, page_width=600.0)
        self.assertEqual(
            [e.text for e in ordered],
            [
                "## Título Full",
                "Coluna Esquerda 1",
                "Coluna Esquerda 2",
                "Coluna Direita 1",
                "Coluna Direita 2",
            ],
        )

    def test_chunk_pages_preserves_tables_and_sections(self) -> None:
        table_md = (
            "| Arma | Dano |\n"
            "| --- | --- |\n"
            "| Espada | 1d8 |\n"
            "| Machado | 1d12 |"
        )
        pages = [
            PageContent(
                page_number=10,
                markdown=f"## Combate\n\nRegras básicas de ataque.\n\n{table_md}",
            )
        ]
        chunks = chunk_pages(pages, file_name="Livro.pdf")
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].section_title, "Combate")
        self.assertEqual(chunks[0].page_number, 10)
        self.assertTrue(chunks[0].has_table)
        self.assertIn("| Espada | 1d8 |", chunks[0].content)

    def test_chunk_pages_splits_huge_table_repeating_header(self) -> None:
        rows = ["| Magia | Custo | Efeito |", "| --- | --- | --- |"]
        for i in range(120):
            rows.append(
                f"| Magia {i:03d} | {i} PM | Descrição detalhada do efeito mágico número {i} com texto extra |"
            )
        huge_table = "\n".join(rows)
        chunks = chunk_pages(
            [PageContent(page_number=42, markdown=f"## Magias\n\n{huge_table}")],
            file_name="Grimorio.pdf",
        )
        self.assertGreaterEqual(len(chunks), 2)
        for ch in chunks:
            self.assertTrue(ch.has_table)
            self.assertIn("| Magia | Custo | Efeito |", ch.content)

    def test_bm25_index_diacritics_and_filter(self) -> None:
        idx = BM25Index(
            [
                ("Condições", "Agarrado: o alvo fica desprevenido e imóvel."),
                ("Equipamento", "Armadura completa concede bônus na CA."),
            ]
        )
        hits = idx.rank("condicao agarrado", top_k=5)
        self.assertEqual(hits[0][0], 0)

        filtered = idx.rank("agarrado", top_k=5, allowed_indices={1})
        self.assertEqual(filtered, [])

    def test_think_tag_filter_streaming(self) -> None:
        flt = _ThinkTagFilter()
        pieces = ["<thi", "nk>raciocínio ", "oculto</th", "ink>\n\n### Resumo Direto"]
        out = "".join(flt.feed(p) for p in pieces) + flt.flush()
        self.assertEqual(out, "### Resumo Direto")

    def test_stream_groq_chat_decodes_utf8_even_with_latin1_default(self) -> None:
        class _FakeResponse:
            status_code = 200
            encoding = "ISO-8859-1"
            text = ""

            def iter_lines(self, decode_unicode: bool = False):
                payload = (
                    'data: {"choices":[{"delta":{"content":"Praga é uma magia de 5º nível — Conjurações e magias (Pág. 153)."}}]}'
                ).encode("utf-8")
                if decode_unicode:
                    yield payload.decode(self.encoding)
                else:
                    yield payload
                yield b"data: [DONE]"

            def close(self) -> None:
                pass

        class _FakeSession:
            def post(self, *args, **kwargs):
                return _FakeResponse()

        chunks = list(
            stream_groq_chat(
                api_key="test-key",
                model="qwen/qwen3.8-27b",
                base_url="https://api.groq.com/openai/v1",
                system_prompt="sys",
                user_prompt="usr",
                session=_FakeSession(),
            )
        )
        self.assertEqual(
            "".join(chunks),
            "Praga é uma magia de 5º nível — Conjurações e magias (Pág. 153).",
        )


if __name__ == "__main__":
    unittest.main()
