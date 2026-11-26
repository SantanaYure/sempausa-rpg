#!/usr/bin/env python3
"""
sempausa-rpg — Fase 1: Protótipo CLI de Validação do Pipeline de RAG.

Implementa de forma isolada (sem servidor web / sem banco externo obrigatório)
a especificação definida em `.specs/02-rag-pipeline.md`:
  - Detecção de PDF escaneado (sem texto selecionável)
  - Extração de PDF multi-coluna (PyMuPDF) + tabelas em Markdown (pdfplumber)
  - Suporte a PDF, MD, TXT, DOCX e HTML
  - Chunking estrutural com preservação de tabelas e metadados de seção/página
  - Busca híbrida (Embeddings Gemini + BM25 lexical + RRF) com cache opcional em SQLite
  - Prompt de grounding estrito com streaming via Gemini API e métricas de latência (TTFT)

Uso:
  python scripts/validate_rag.py caminho/para/livro.pdf
  python scripts/validate_rag.py caminho/para/livro.pdf -q "Como funciona agarrar?"
  python scripts/validate_rag.py caminho/para/livro.pdf --questions-file perguntas.txt
  python scripts/validate_rag.py caminho/para/livro.pdf --inspect-chunks
"""

from __future__ import annotations

import argparse
import hashlib
import math
import os
import re
import sqlite3
import statistics
import sys
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

# Garantir saída UTF-8 limpa no terminal do Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None


# ============================================================================
# Constantes da Especificação (.specs/02-rag-pipeline.md)
# ============================================================================

MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB
SUPPORTED_EXTENSIONS = {".pdf", ".md", ".txt", ".docx", ".html", ".htm"}

TARGET_CHUNK_CHARS = 2400
MAX_CHUNK_CHARS = 3200
MAX_TABLE_CHUNK_CHARS = 6000
CHUNK_OVERLAP_CHARS = 350

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIM = 768

REFUSAL_RESPONSE = (
    "### Resumo Direto (TL;DR)\n"
    "Não encontrei essa regra nos documentos carregados nesta mesa.\n\n"
    "### Detalhes / Exceções\n"
    "Os trechos recuperados dos arquivos enviados não mencionam essa mecânica ou termo. "
    "Verifique se o livro correto foi carregado ou tente reformular com o termo exato usado no sistema.\n\n"
    "### Fontes Citadas\n"
    "Nenhuma fonte aplicável encontrada."
)

SYSTEM_PROMPT = """Você é o assistente de regras do sempausa-rpg, projetado para ajudar mestres e jogadores de RPG de mesa a consultar regras em poucos segundos durante uma sessão ao vivo.

REGRAS ABSOLUTAS (INVIOLÁVEIS):
1. FONTE ÚNICA DE VERDADE: Responda EXCLUSIVAMENTE com base nos <TRECHOS_DO_LIVRO> fornecidos abaixo.
2. ZERO ALUCINAÇÃO / ZERO CONHECIMENTO EXTERNO: NUNCA use conhecimento prévio sobre D&D, Tormenta, Pathfinder, Ordem Paranormal ou qualquer outro sistema de RPG, mesmo que você reconheça o livro. Se uma regra, número, dado, custo, condição ou exceção NÃO estiver explicitamente escrita nos trechos fornecidos, NÃO complete nem suponha.
3. RECUSA EXPLÍCITA: Se os trechos fornecidos não contiverem a resposta para a pergunta do usuário, responda APENAS:
   "### Resumo Direto (TL;DR)\\nNão encontrei essa regra nos documentos carregados nesta mesa.\\n\\n### Detalhes / Exceções\\nOs trechos recuperados dos arquivos enviados não mencionam essa mecânica ou termo. Verifique se o livro correto foi carregado ou tente reformular com o termo exato usado no sistema.\\n\\n### Fontes Citadas\\nNenhuma fonte aplicável encontrada."
4. CITAÇÃO OBRIGATÓRIA: Toda afirmação de regra deve citar a fonte exata no formato [Nome do Arquivo — Pág. X] usando apenas os metadados presentes nos trechos.
5. TABELAS E NÚMEROS: Preserve fielmente valores numéricos, fórmulas de dados (ex: 1d20, 2d6+3), custos e modificadores exatamente como constam nos trechos. Se houver tabela relevante, reproduza apenas as linhas pertinentes em Markdown.
6. TOM DE MESA: Seja direto, claro, escaneável e objetivo em Português (pt-BR) — o mestre está com jogadores esperando.

FORMATO OBRIGATÓRIO DA RESPOSTA (use exatamente estes três títulos Markdown):

### Resumo Direto (TL;DR)
(1 a 3 frases curtas e diretas resolvendo a dúvida imediatamente para destravar a mesa.)

### Detalhes / Exceções
(Lista objetiva com passo a passo, modificadores, condições, exceções ou recorte de tabela relevante, sempre citando [Arquivo — Pág. X]. Se não houver exceções nos trechos, informe brevemente.)

### Fontes Citadas
(Lista em tópicos no formato: `- **<file_name>** — Seção: *<section_title>* (Pág. <page_number>)`)"""


# ============================================================================
# Exceções e Estruturas de Dados
# ============================================================================


class ScannedPDFError(RuntimeError):
    """Lançada quando o PDF parece ser escaneado (sem texto selecionável)."""


@dataclass
class PageContent:
    page_number: int
    markdown: str


@dataclass
class Chunk:
    file_name: str
    page_number: int
    section_title: str
    chunk_index: int
    has_table: bool
    token_count: int
    content: str

    def contextualized_text(self) -> str:
        header = f"[Livro: {self.file_name} | Seção: {self.section_title} | Pág. {self.page_number}]"
        return f"{header}\n{self.content}"


@dataclass
class RetrievedChunk:
    chunk: Chunk
    cosine_similarity: float
    lexical_score: float
    vec_rank: int | None
    lex_rank: int | None
    rrf_score: float


@dataclass
class LayoutElement:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    is_table: bool = False


# ============================================================================
# Utilitários de Texto e Tabelas Markdown
# ============================================================================


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def clean_hyphenation(text: str) -> str:
    """Une palavras quebradas por hífen em fim de linha sem corromper listas/tabelas."""
    return re.sub(r"([A-Za-zÀ-ÿ])-\n([a-zà-ÿ])", r"\1\2", text)


def table_rows_to_markdown(rows: list[list[str | None]]) -> str:
    """Converte matriz extraída de tabela para Markdown Pipe Table limpa."""
    cleaned: list[list[str]] = []
    for row in rows:
        if not row:
            continue
        cells = [
            re.sub(r"\s+", " ", (cell or "")).strip().replace("|", "\\|")
            for cell in row
        ]
        if any(cells):
            cleaned.append(cells)

    if len(cleaned) < 2:
        return ""

    num_cols = max(len(r) for r in cleaned)
    if num_cols < 2:
        return ""

    normalized = [r + [""] * (num_cols - len(r)) for r in cleaned]
    header = "| " + " | ".join(normalized[0]) + " |"
    separator = "| " + " | ".join(["---"] * num_cols) + " |"
    body = ["| " + " | ".join(r) + " |" for r in normalized[1:]]
    return "\n".join([header, separator, *body])


def bbox_overlap_ratio(inner: tuple[float, float, float, float], outer: tuple[float, float, float, float]) -> float:
    """Retorna a fração da área de `inner` que sobrepõe `outer`."""
    ix0 = max(inner[0], outer[0])
    iy0 = max(inner[1], outer[1])
    ix1 = min(inner[2], outer[2])
    iy1 = min(inner[3], outer[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter_area = (ix1 - ix0) * (iy1 - iy0)
    inner_area = max((inner[2] - inner[0]) * (inner[3] - inner[1]), 1e-6)
    return inter_area / inner_area


def sort_elements_multicolumn(elements: list[LayoutElement], page_width: float) -> list[LayoutElement]:
    """
    Ordena elementos de uma página em layout multi-coluna (1 ou 2 colunas)
    respeitando faixas horizontais separadas por elementos full-width.
    """
    if not elements:
        return []

    mid_x = page_width / 2.0
    full_width_threshold = page_width * 0.62
    center_margin = page_width * 0.08

    full_width: list[LayoutElement] = []
    column_elems: list[LayoutElement] = []

    for el in elements:
        width = el.x1 - el.x0
        crosses_center = el.x0 < (mid_x - center_margin) and el.x1 > (mid_x + center_margin)
        if width >= full_width_threshold or crosses_center:
            full_width.append(el)
        else:
            column_elems.append(el)

    full_width.sort(key=lambda e: (e.y0, e.x0))

    # Construir faixas horizontais entre elementos full-width
    ordered: list[LayoutElement] = []
    prev_y = -1e9

    def flush_band(y_min: float, y_max: float) -> None:
        band = [e for e in column_elems if y_min <= ((e.y0 + e.y1) / 2.0) < y_max]
        left = [e for e in band if ((e.x0 + e.x1) / 2.0) <= mid_x]
        right = [e for e in band if ((e.x0 + e.x1) / 2.0) > mid_x]
        left.sort(key=lambda e: (e.y0, e.x0))
        right.sort(key=lambda e: (e.y0, e.x0))
        ordered.extend(left)
        ordered.extend(right)

    for fw in full_width:
        flush_band(prev_y, fw.y0)
        ordered.append(fw)
        prev_y = fw.y1

    flush_band(prev_y, 1e9)
    return ordered


# ============================================================================
# Extração de Documentos (PDF, MD, TXT, DOCX, HTML)
# ============================================================================


def _sample_page_indices(total_pages: int, max_samples: int = 20) -> list[int]:
    if total_pages <= max_samples:
        return list(range(total_pages))
    step = (total_pages - 1) / (max_samples - 1)
    return sorted({int(round(i * step)) for i in range(max_samples)})


def detect_scanned_pdf(fitz_doc) -> None:
    """Detecta PDF escaneado antes da indexação conforme `.specs/02-rag-pipeline.md`."""
    total_pages = len(fitz_doc)
    if total_pages == 0:
        raise ScannedPDFError("O arquivo PDF está vazio (0 páginas).")

    sample_indices = _sample_page_indices(total_pages, max_samples=20)
    alnum_counts: list[int] = []
    for idx in sample_indices:
        raw_text = fitz_doc[idx].get_text("text") or ""
        alnum_count = sum(1 for ch in raw_text if ch.isalnum())
        alnum_counts.append(alnum_count)

    avg_chars = sum(alnum_counts) / len(alnum_counts)
    low_text_ratio = sum(1 for c in alnum_counts if c < 30) / len(alnum_counts)

    if avg_chars < 50 or (low_text_ratio >= 0.80 and avg_chars < 100):
        raise ScannedPDFError(
            "Este PDF parece ser escaneado (somente imagem) e não possui texto selecionável. "
            "Na versão atual, envie um PDF com texto pesquisável ou um arquivo DOCX/MD/TXT. "
            f"(Diagnóstico: média de {avg_chars:.1f} caracteres/página em {len(sample_indices)} páginas amostradas.)"
        )


def _estimate_body_font_size(fitz_doc) -> float:
    sizes: list[float] = []
    for idx in _sample_page_indices(len(fitz_doc), max_samples=15):
        page_dict = fitz_doc[idx].get_text("dict")
        for block in page_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    txt = (span.get("text") or "").strip()
                    if len(txt) >= 3:
                        sizes.append(round(float(span.get("size", 10.0)), 1))
    return statistics.median(sizes) if sizes else 10.0


def extract_pdf(
    path: Path,
    max_pages: int | None = None,
    page_range: tuple[int, int] | None = None,
) -> list[PageContent]:
    try:
        import pymupdf as fitz
        import pdfplumber
    except ImportError as exc:
        raise RuntimeError(
            "Dependências de PDF ausentes. Instale com: pip install pymupdf pdfplumber"
        ) from exc

    fitz_doc = fitz.open(path)
    try:
        detect_scanned_pdf(fitz_doc)
        body_font_size = _estimate_body_font_size(fitz_doc)
        doc_len = len(fitz_doc)
        if page_range is not None:
            start_idx = max(0, page_range[0] - 1)
            end_idx = min(doc_len, page_range[1])
            page_indices = list(range(start_idx, end_idx))
        else:
            total_pages = doc_len if max_pages is None else min(doc_len, max_pages)
            page_indices = list(range(total_pages))

        pages: list[PageContent] = []
        with pdfplumber.open(path) as plumber_pdf:
            for pos, page_idx in enumerate(page_indices, start=1):
                if len(page_indices) >= 40 and pos % 50 == 0:
                    print(f"    ... página {page_idx + 1}/{page_indices[-1] + 1}", flush=True)
                fitz_page = fitz_doc[page_idx]
                plumber_page = plumber_pdf.pages[page_idx]
                page_width = float(fitz_page.rect.width)
                page_height = float(fitz_page.rect.height)

                elements: list[LayoutElement] = []
                table_bboxes: list[tuple[float, float, float, float]] = []

                # 1. Tabelas via pdfplumber
                try:
                    found_tables = plumber_page.find_tables(
                        table_settings={
                            "vertical_strategy": "lines",
                            "horizontal_strategy": "lines",
                        }
                    )
                except Exception:
                    found_tables = []

                for tbl in found_tables:
                    md_table = table_rows_to_markdown(tbl.extract() or [])
                    if not md_table:
                        continue
                    bbox = tuple(float(v) for v in tbl.bbox)
                    table_bboxes.append(bbox)
                    elements.append(
                        LayoutElement(
                            x0=bbox[0],
                            y0=bbox[1],
                            x1=bbox[2],
                            y1=bbox[3],
                            text=md_table,
                            is_table=True,
                        )
                    )

                # 2. Blocos de texto via PyMuPDF (ignorando sobreposição com tabelas e cabeçalhos/rodapés)
                page_dict = fitz_page.get_text("dict")
                for block in page_dict.get("blocks", []):
                    if block.get("type") != 0:
                        continue
                    bbox = tuple(float(v) for v in block["bbox"])
                    if any(bbox_overlap_ratio(bbox, tb) > 0.60 for tb in table_bboxes):
                        continue

                    lines_text: list[str] = []
                    span_sizes: list[float] = []
                    bold_chars = 0
                    total_chars = 0

                    for line in block.get("lines", []):
                        line_parts: list[str] = []
                        for span in line.get("spans", []):
                            stxt = span.get("text") or ""
                            if stxt.strip():
                                line_parts.append(stxt)
                                span_sizes.append(float(span.get("size", body_font_size)))
                                total_chars += len(stxt.strip())
                                # bit 4 (16) indica bold no PyMuPDF
                                if int(span.get("flags", 0)) & 16:
                                    bold_chars += len(stxt.strip())
                        joined_line = "".join(line_parts).strip()
                        if joined_line:
                            lines_text.append(joined_line)

                    raw_block = "\n".join(lines_text).strip()
                    if not raw_block:
                        continue

                    # Filtrar cabeçalhos e rodapés curtos nas margens extremas (<5% ou >95%)
                    if (bbox[3] < page_height * 0.05 or bbox[1] > page_height * 0.95) and len(raw_block) <= 60:
                        continue

                    cleaned_block = clean_hyphenation(raw_block)
                    max_size = max(span_sizes) if span_sizes else body_font_size
                    is_mostly_bold = total_chars > 0 and (bold_chars / total_chars) >= 0.75

                    # Promover títulos detectados por tamanho de fonte para Markdown heading
                    if len(cleaned_block) <= 120 and "\n" not in cleaned_block:
                        if max_size >= body_font_size * 1.45:
                            cleaned_block = f"## {cleaned_block}"
                        elif max_size >= body_font_size * 1.22 or (
                            is_mostly_bold and cleaned_block.isupper() and len(cleaned_block) >= 4
                        ):
                            cleaned_block = f"### {cleaned_block}"

                    elements.append(
                        LayoutElement(
                            x0=bbox[0],
                            y0=bbox[1],
                            x1=bbox[2],
                            y1=bbox[3],
                            text=cleaned_block,
                            is_table=False,
                        )
                    )

                ordered = sort_elements_multicolumn(elements, page_width)
                page_md = "\n\n".join(el.text for el in ordered).strip()
                if page_md:
                    pages.append(PageContent(page_number=page_idx + 1, markdown=page_md))

        return pages
    finally:
        fitz_doc.close()


def extract_markdown_or_text(path: Path) -> list[PageContent]:
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raw = path.read_text(encoding="latin-1")

    # Suporta separadores explícitos de página (\f ou <!-- page: X -->)
    page_marker_re = re.compile(r"(?:\f|<!--\s*page\s*:\s*(\d+)\s*-->)", re.IGNORECASE)
    if page_marker_re.search(raw):
        parts = re.split(r"\f|<!--\s*page\s*:\s*\d+\s*-->", raw, flags=re.IGNORECASE)
        pages = [
            PageContent(page_number=i + 1, markdown=part.strip())
            for i, part in enumerate(parts)
            if part.strip()
        ]
        return pages or [PageContent(page_number=1, markdown=raw.strip())]

    return [PageContent(page_number=1, markdown=raw.strip())] if raw.strip() else []


def extract_docx(path: Path) -> list[PageContent]:
    try:
        import docx
        from docx.oxml.table import CT_Tbl
        from docx.oxml.text.paragraph import CT_P
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as exc:
        raise RuntimeError("Dependência ausente para DOCX. Instale com: pip install python-docx") from exc

    document = docx.Document(path)
    blocks: list[str] = []
    for child in document.element.body.iterchildren():
        if isinstance(child, CT_P):
            p = Paragraph(child, document)
            txt = p.text.strip()
            if not txt:
                continue
            style_name = (p.style.name if p.style else "").lower()
            if style_name.startswith("heading 1"):
                blocks.append(f"# {txt}")
            elif style_name.startswith("heading 2"):
                blocks.append(f"## {txt}")
            elif style_name.startswith("heading 3"):
                blocks.append(f"### {txt}")
            else:
                blocks.append(txt)
        elif isinstance(child, CT_Tbl):
            tbl = Table(child, document)
            rows = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
            md_tbl = table_rows_to_markdown(rows)
            if md_tbl:
                blocks.append(md_tbl)

    full_md = "\n\n".join(blocks).strip()
    return [PageContent(page_number=1, markdown=full_md)] if full_md else []


def extract_html(path: Path) -> list[PageContent]:
    try:
        from bs4 import BeautifulSoup
    except ImportError as exc:
        raise RuntimeError("Dependência ausente para HTML. Instale com: pip install beautifulsoup4") from exc

    raw = path.read_text(encoding="utf-8", errors="replace")
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "noscript"]):
        tag.decompose()

    blocks: list[str] = []
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "table"]):
        if el.name == "table":
            rows = []
            for tr in el.find_all("tr"):
                cells = [td.get_text(" ", strip=True) for td in tr.find_all(["th", "td"])]
                if cells:
                    rows.append(cells)
            md_tbl = table_rows_to_markdown(rows)
            if md_tbl:
                blocks.append(md_tbl)
        elif el.find_parent("table") is not None:
            continue
        else:
            txt = el.get_text(" ", strip=True)
            if not txt:
                continue
            if el.name == "h1":
                blocks.append(f"# {txt}")
            elif el.name == "h2":
                blocks.append(f"## {txt}")
            elif el.name in ("h3", "h4"):
                blocks.append(f"### {txt}")
            elif el.name == "li":
                blocks.append(f"- {txt}")
            else:
                blocks.append(txt)

    full_md = "\n\n".join(blocks).strip()
    return [PageContent(page_number=1, markdown=full_md)] if full_md else []


def extract_document(
    path: Path,
    max_pages: int | None = None,
    page_range: tuple[int, int] | None = None,
) -> list[PageContent]:
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Extensão '{ext}' não suportada. Use: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    if path.stat().st_size > MAX_FILE_SIZE_BYTES:
        raise ValueError("O arquivo excede o limite de 50 MB da V1.")

    if ext == ".pdf":
        return extract_pdf(path, max_pages=max_pages, page_range=page_range)
    if ext in (".md", ".txt"):
        return extract_markdown_or_text(path)
    if ext == ".docx":
        return extract_docx(path)
    return extract_html(path)


# ============================================================================
# Chunking Estrutural (Preservação de Tabelas e Seções)
# ============================================================================


def _is_markdown_table(block: str) -> bool:
    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    if len(lines) < 2:
        return False
    return lines[0].startswith("|") and bool(re.match(r"^\|[\s:\-|]+\|$", lines[1]))


def _is_heading(block: str) -> tuple[int, str] | None:
    m = re.match(r"^(#{1,4})\s+(.+)$", block.strip())
    if not m:
        return None
    return len(m.group(1)), m.group(2).strip()


def _split_large_table(table_md: str, max_chars: int) -> list[str]:
    """Divide tabelas gigantes por linhas repetindo o cabeçalho em cada parte."""
    if len(table_md) <= max_chars:
        return [table_md]

    lines = table_md.splitlines()
    if len(lines) < 3:
        return [table_md]

    header_block = f"{lines[0]}\n{lines[1]}"
    body_lines = lines[2:]
    parts: list[str] = []
    current_lines = [header_block]
    current_len = len(header_block)

    for row in body_lines:
        if current_len + len(row) + 1 > max_chars and len(current_lines) > 1:
            parts.append("\n".join(current_lines))
            current_lines = [header_block, row]
            current_len = len(header_block) + len(row) + 1
        else:
            current_lines.append(row)
            current_len += len(row) + 1

    if len(current_lines) > 1:
        parts.append("\n".join(current_lines))
    return parts


def _split_page_into_units(page_md: str) -> list[str]:
    """Segmenta o Markdown da página mantendo tabelas inteiras como unidades atômicas."""
    raw_blocks = re.split(r"\n{2,}", page_md.strip())
    units: list[str] = []
    for block in raw_blocks:
        b = block.strip()
        if not b:
            continue
        if _is_markdown_table(b):
            units.extend(_split_large_table(b, MAX_TABLE_CHUNK_CHARS))
        else:
            units.append(b)
    return units


def chunk_pages(pages: list[PageContent], file_name: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    current_section = "Geral"
    buffer: list[str] = []
    buffer_page: int = pages[0].page_number if pages else 1
    buffer_section: str = current_section
    buffer_has_table = False

    def flush(apply_overlap_source: bool = False) -> str:
        nonlocal buffer, buffer_has_table
        if not buffer:
            return ""
        content = "\n\n".join(buffer).strip()
        if not content:
            buffer = []
            buffer_has_table = False
            return ""

        chunks.append(
            Chunk(
                file_name=file_name,
                page_number=buffer_page,
                section_title=buffer_section,
                chunk_index=len(chunks),
                has_table=buffer_has_table,
                token_count=max(1, len(content) // 4),
                content=content,
            )
        )
        overlap_text = ""
        if apply_overlap_source and not _is_markdown_table(buffer[-1]):
            tail = content[-CHUNK_OVERLAP_CHARS:]
            # Cortar na primeira quebra de espaço para não começar no meio de uma palavra
            space_idx = tail.find(" ")
            overlap_text = tail[space_idx + 1 :].strip() if space_idx != -1 else tail.strip()
        buffer = []
        buffer_has_table = False
        return overlap_text

    for page in pages:
        units = _split_page_into_units(page.markdown)
        for unit in units:
            heading_info = _is_heading(unit)
            is_table = _is_markdown_table(unit)
            current_len = sum(len(x) for x in buffer) + max(0, (len(buffer) - 1) * 2)

            if heading_info:
                level, title = heading_info
                if level <= 2 and current_len >= 400:
                    flush(apply_overlap_source=False)
                current_section = title[:250]
                if not buffer:
                    buffer_page = page.page_number
                    buffer_section = current_section
                buffer.append(unit)
                continue

            if not buffer:
                buffer_page = page.page_number
                buffer_section = current_section

            if is_table:
                if current_len > 0 and (current_len + len(unit) + 2) > MAX_CHUNK_CHARS:
                    flush(apply_overlap_source=False)
                    buffer_page = page.page_number
                    buffer_section = current_section
                buffer.append(unit)
                buffer_has_table = True
                if sum(len(x) for x in buffer) >= TARGET_CHUNK_CHARS:
                    flush(apply_overlap_source=False)
                continue

            # Texto corrido
            if current_len > 0 and (current_len + len(unit) + 2) > MAX_CHUNK_CHARS:
                overlap = flush(apply_overlap_source=True)
                buffer_page = page.page_number
                buffer_section = current_section
                if overlap:
                    buffer.append(overlap)

            buffer.append(unit)

            if sum(len(x) for x in buffer) >= TARGET_CHUNK_CHARS:
                overlap = flush(apply_overlap_source=True)
                buffer_page = page.page_number
                buffer_section = current_section
                if overlap:
                    buffer.append(overlap)

    flush(apply_overlap_source=False)
    return chunks


# ============================================================================
# Busca Lexical (BM25 em Memória) + Busca Vetorial + RRF
# ============================================================================

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Tokenização com remoção de acentos mantendo termos técnicos e siglas (CA, d20, etc.)."""
    normalized = unicodedata.normalize("NFKD", text.lower())
    ascii_text = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return _TOKEN_RE.findall(ascii_text)


class BM25Index:
    """BM25 leve em Python puro com peso dobrado para `section_title`."""

    def __init__(self, chunks: Sequence[Chunk], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.doc_freqs: list[Counter[str]] = []
        self.doc_lens: list[int] = []
        df: Counter[str] = Counter()

        for ch in chunks:
            title_tokens = tokenize(ch.section_title)
            body_tokens = tokenize(ch.content)
            # Título com peso 2x (equivalente ao setweight 'A' do PostgreSQL FTS)
            tokens = title_tokens + title_tokens + body_tokens
            tf = Counter(tokens)
            self.doc_freqs.append(tf)
            self.doc_lens.append(len(tokens))
            for term in tf:
                df[term] += 1

        self.num_docs = len(chunks)
        self.avg_dl = (sum(self.doc_lens) / self.num_docs) if self.num_docs else 1.0
        self.idf: dict[str, float] = {
            term: math.log(1.0 + (self.num_docs - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def search(self, query: str, top_k: int = 20) -> list[tuple[int, float]]:
        q_tokens = tokenize(query)
        if not q_tokens or self.num_docs == 0:
            return []

        scores: list[tuple[int, float]] = []
        for idx, tf in enumerate(self.doc_freqs):
            dl = self.doc_lens[idx]
            score = 0.0
            for term in q_tokens:
                freq = tf.get(term, 0)
                if freq == 0:
                    continue
                idf = self.idf.get(term, 0.0)
                denom = freq + self.k1 * (1.0 - self.b + self.b * (dl / self.avg_dl))
                score += idf * (freq * (self.k1 + 1.0)) / denom
            if score > 0.0:
                scores.append((idx, score))

        scores.sort(key=lambda x: x[1], reverse=True)
        return scores[:top_k]


# ============================================================================
# Cliente Gemini (Embeddings + Streaming) e Cache Local SQLite
# ============================================================================


def create_gemini_client(api_key: str):
    try:
        from google import genai
    except ImportError as exc:
        raise RuntimeError("Dependência ausente: instale com `pip install google-genai`") from exc
    return genai.Client(api_key=api_key)


def _parse_retry_delay_seconds(exc: Exception, default: float = 35.0) -> float:
    msg = str(exc)
    m = re.search(r"retry in (\d+(?:\.\d+)?)s", msg, re.IGNORECASE)
    if m:
        return min(float(m.group(1)) + 2.0, 90.0)
    m2 = re.search(r"'retryDelay':\s*'(\d+)s'", msg)
    if m2:
        return min(float(m2.group(1)) + 2.0, 90.0)
    return default


def embed_texts(
    client,
    model: str,
    texts: list[str],
    task_type: str,
    batch_size: int = 20,
    show_progress: bool = False,
):
    import numpy as np
    from google.genai import types

    vectors: list[list[float]] = []
    total = len(texts)
    for i in range(0, total, batch_size):
        batch = texts[i : i + batch_size]
        for attempt in range(1, 7):
            try:
                resp = client.models.embed_content(
                    model=model,
                    contents=batch,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=EMBEDDING_DIM,
                    ),
                )
                break
            except Exception as exc:
                err_str = str(exc)
                if ("429" in err_str or "RESOURCE_EXHAUSTED" in err_str) and attempt < 6:
                    wait_s = _parse_retry_delay_seconds(exc)
                    print(
                        f"    [Rate limit 429] Aguardando {wait_s:.0f}s antes de retomar "
                        f"(lote {i + 1}-{min(i + batch_size, total)}/{total}, tentativa {attempt}/5)...",
                        flush=True,
                    )
                    time.sleep(wait_s)
                    continue
                raise
        for emb in resp.embeddings:
            vectors.append(list(emb.values))
        if show_progress and total > batch_size:
            print(f"    ... embeddings {min(i + batch_size, total)}/{total}", flush=True)
    return np.asarray(vectors, dtype=np.float32)


def _cache_path_for(file_hash: str, embedding_model: str, cache_dir: Path) -> Path:
    safe_model = re.sub(r"[^a-zA-Z0-9._-]+", "_", embedding_model)
    return cache_dir / f"{file_hash[:16]}_{safe_model}.sqlite3"


def load_index_from_sqlite(db_path: Path):
    import numpy as np

    if not db_path.exists():
        return None
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT file_name, page_number, section_title, chunk_index,
                   has_table, token_count, content, embedding
            FROM chunks
            ORDER BY chunk_index ASC
            """
        ).fetchall()
        if not rows:
            return None
        chunks: list[Chunk] = []
        vecs = []
        for r in rows:
            chunks.append(
                Chunk(
                    file_name=r[0],
                    page_number=r[1],
                    section_title=r[2],
                    chunk_index=r[3],
                    has_table=bool(r[4]),
                    token_count=r[5],
                    content=r[6],
                )
            )
            vecs.append(np.frombuffer(r[7], dtype=np.float32))
        return chunks, np.vstack(vecs)
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def save_index_to_sqlite(db_path: Path, chunks: Sequence[Chunk], embeddings) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE chunks (
                chunk_index INTEGER PRIMARY KEY,
                file_name TEXT NOT NULL,
                page_number INTEGER NOT NULL,
                section_title TEXT NOT NULL,
                has_table INTEGER NOT NULL,
                token_count INTEGER NOT NULL,
                content TEXT NOT NULL,
                embedding BLOB NOT NULL
            )
            """
        )
        conn.executemany(
            """
            INSERT INTO chunks (
                chunk_index, file_name, page_number, section_title,
                has_table, token_count, content, embedding
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    ch.chunk_index,
                    ch.file_name,
                    ch.page_number,
                    ch.section_title,
                    int(ch.has_table),
                    ch.token_count,
                    ch.content,
                    embeddings[i].astype("float32").tobytes(),
                )
                for i, ch in enumerate(chunks)
            ],
        )
        conn.commit()
    finally:
        conn.close()


class HybridRAGValidator:
    def __init__(
        self,
        client,
        chunks: list[Chunk],
        embeddings,
        gemini_model: str,
        embedding_model: str,
        top_k_vector: int = 20,
        top_k_lexical: int = 20,
        final_top_k: int = 6,
        rrf_k: int = 60,
        min_cosine_similarity: float = 0.45,
    ) -> None:
        import numpy as np

        self.client = client
        self.chunks = chunks
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        self.norm_embeddings = embeddings / np.maximum(norms, 1e-12)
        self.bm25 = BM25Index(chunks)
        self.gemini_model = gemini_model
        self.embedding_model = embedding_model
        self.top_k_vector = top_k_vector
        self.top_k_lexical = top_k_lexical
        self.final_top_k = final_top_k
        self.rrf_k = rrf_k
        self.min_cosine_similarity = min_cosine_similarity

    def retrieve(self, question: str) -> list[RetrievedChunk]:
        import numpy as np

        q_vec = embed_texts(
            self.client,
            self.embedding_model,
            [question],
            task_type="RETRIEVAL_QUERY",
        )[0]
        q_vec = q_vec / max(float(np.linalg.norm(q_vec)), 1e-12)

        sims = self.norm_embeddings @ q_vec
        top_vec_idx = np.argsort(-sims)[: self.top_k_vector]
        vec_ranks = {int(idx): (rank + 1, float(sims[idx])) for rank, idx in enumerate(top_vec_idx)}

        lex_hits = self.bm25.search(question, top_k=self.top_k_lexical)
        lex_ranks = {idx: (rank + 1, score) for rank, (idx, score) in enumerate(lex_hits)}

        candidate_ids = set(vec_ranks.keys()) | set(lex_ranks.keys())
        fused: list[RetrievedChunk] = []
        for idx in candidate_ids:
            v_rank, v_sim = vec_ranks.get(idx, (None, float(sims[idx])))
            l_rank, l_score = lex_ranks.get(idx, (None, 0.0))
            rrf = (1.0 / (self.rrf_k + v_rank) if v_rank else 0.0) + (
                1.0 / (self.rrf_k + l_rank) if l_rank else 0.0
            )
            fused.append(
                RetrievedChunk(
                    chunk=self.chunks[idx],
                    cosine_similarity=v_sim,
                    lexical_score=l_score,
                    vec_rank=v_rank,
                    lex_rank=l_rank,
                    rrf_score=rrf,
                )
            )

        fused.sort(key=lambda r: (r.rrf_score, r.cosine_similarity), reverse=True)
        return fused[: self.final_top_k]

    def answer_stream(self, question: str, show_debug: bool = True) -> None:
        from google.genai import types

        t0 = time.perf_counter()
        retrieved = self.retrieve(question)

        # Gate de confiança pré-LLM (conforme .specs/02-rag-pipeline.md)
        filtered = [
            r
            for r in retrieved
            if r.cosine_similarity >= self.min_cosine_similarity or r.lexical_score > 0.0
        ]
        if not filtered:
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            print("\n" + REFUSAL_RESPONSE)
            print(f"\n[Gate pré-LLM: recusa imediata | {elapsed_ms} ms | 0 tokens de LLM]")
            return

        # Montar contexto estruturado
        excerpts_blocks: list[str] = []
        for i, item in enumerate(filtered, start=1):
            ch = item.chunk
            excerpts_blocks.append(
                f"[TRECHO {i} | Arquivo: {ch.file_name} | Seção: {ch.section_title} | Página: {ch.page_number}]\n"
                f"{ch.content}"
            )

        user_prompt = (
            "<TRECHOS_DO_LIVRO>\n"
            + "\n\n".join(excerpts_blocks)
            + "\n</TRECHOS_DO_LIVRO>\n\n"
            f"<PERGUNTA_DA_MESA>\n{question}\n</PERGUNTA_DA_MESA>\n\n"
            "Responda seguindo estritamente o formato obrigatório e utilizando apenas os trechos acima."
        )

        print()
        ttft_ms: int | None = None
        stream = self.client.models.generate_content_stream(
            model=self.gemini_model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.1,
                top_p=0.85,
                max_output_tokens=1024,
            ),
        )
        for part in stream:
            text = getattr(part, "text", None)
            if text:
                if ttft_ms is None:
                    ttft_ms = int((time.perf_counter() - t0) * 1000)
                print(text, end="", flush=True)

        total_ms = int((time.perf_counter() - t0) * 1000)
        print("\n")
        print(
            f"[Métricas] Modelo: {self.gemini_model} | "
            f"TTFT: {ttft_ms or total_ms} ms | Total: {total_ms} ms"
        )

        if show_debug:
            print("[Trechos Recuperados (RRF Híbrido)]")
            for i, item in enumerate(filtered, start=1):
                ch = item.chunk
                tag = " [TABELA]" if ch.has_table else ""
                print(
                    f"  {i}. {ch.file_name} — Pág. {ch.page_number} | Seção: {ch.section_title}{tag} | "
                    f"cos={item.cosine_similarity:.3f} bm25={item.lexical_score:.2f} rrf={item.rrf_score:.4f}"
                )


# ============================================================================
# CLI Principal
# ============================================================================


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="sempausa-rpg (Fase 1) — Validador CLI do pipeline de extração + RAG híbrido."
    )
    parser.add_argument("file", type=Path, help="Caminho para o arquivo (PDF, MD, TXT, DOCX ou HTML).")
    parser.add_argument("-q", "--question", type=str, help="Executa uma única pergunta e encerra.")
    parser.add_argument(
        "--questions-file",
        type=Path,
        help="Arquivo .txt com uma pergunta por linha (ideal para bateria de 15-20 testes).",
    )
    parser.add_argument(
        "--inspect-chunks",
        action="store_true",
        help="Apenas extrai e inspeciona chunks/tabelas (não exige GEMINI_API_KEY).",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Limita o número de páginas extraídas do PDF (útil para testes rápidos).",
    )
    parser.add_argument(
        "--page-range",
        type=str,
        default=None,
        help="Intervalo de páginas do PDF no formato INICIO-FIM (ex: 189-200).",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Ignora o cache SQLite local e refaz extração + embeddings.",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path(".rag_cache"),
        help="Diretório do cache SQLite de embeddings (padrão: .rag_cache).",
    )
    return parser.parse_args(argv)


def _inspect_chunks(chunks: Sequence[Chunk]) -> None:
    tables_count = sum(1 for c in chunks if c.has_table)
    total_tokens = sum(c.token_count for c in chunks)
    print(f"\n=== Inspeção de Chunks ===")
    print(f"Total de chunks : {len(chunks)}")
    print(f"Chunks c/ tabela: {tables_count}")
    print(f"Tokens estimados: {total_tokens}")
    print("\n--- Primeiros 5 chunks ---")
    for ch in chunks[:5]:
        flag = " [TABELA]" if ch.has_table else ""
        preview = ch.content[:350].replace("\n", "\n  ")
        print(
            f"\n[Chunk #{ch.chunk_index} | Pág. {ch.page_number} | Seção: {ch.section_title} | "
            f"~{ch.token_count} tokens{flag}]\n  {preview}{'...' if len(ch.content) > 350 else ''}"
        )


def main(argv: Sequence[str] | None = None) -> int:
    if load_dotenv is not None:
        load_dotenv()

    args = parse_args(argv)
    file_path: Path = args.file

    if not file_path.exists() or not file_path.is_file():
        print(f"[ERRO] Arquivo não encontrado: {file_path}", file=sys.stderr)
        return 1

    gemini_model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    embedding_model = os.getenv("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
    top_k_vector = int(os.getenv("RAG_TOP_K_VECTOR", "20"))
    top_k_lexical = int(os.getenv("RAG_TOP_K_LEXICAL", "20"))
    final_top_k = int(os.getenv("RAG_FINAL_TOP_K", "6"))
    rrf_k = int(os.getenv("RAG_RRF_K", "60"))
    min_cosine = float(os.getenv("RAG_MIN_COSINE_SIMILARITY", "0.45"))

    print(f"=== sempausa-rpg | Validador RAG (Fase 1) ===")
    print(f"Arquivo: {file_path.name} ({file_path.stat().st_size / 1024:.1f} KB)")

    page_range: tuple[int, int] | None = None
    if args.page_range:
        m = re.match(r"^(\d+)-(\d+)$", args.page_range.strip())
        if not m or int(m.group(1)) < 1 or int(m.group(2)) < int(m.group(1)):
            print("[ERRO] --page-range inválido. Use o formato INICIO-FIM (ex: 189-200).", file=sys.stderr)
            return 1
        page_range = (int(m.group(1)), int(m.group(2)))

    # Modo inspeção (não precisa de API key)
    if args.inspect_chunks:
        try:
            t0 = time.perf_counter()
            pages = extract_document(file_path, max_pages=args.max_pages, page_range=page_range)
            chunks = chunk_pages(pages, file_name=file_path.name)
            print(f"Extração concluída em {time.perf_counter() - t0:.2f}s ({len(pages)} página(s)).")
            _inspect_chunks(chunks)
            return 0
        except ScannedPDFError as exc:
            print(f"\n[SCANNED_PDF] {exc}", file=sys.stderr)
            return 2
        except Exception as exc:
            print(f"\n[ERRO] {exc}", file=sys.stderr)
            return 1

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "sua_chave_aqui":
        print(
            "[ERRO] Defina GEMINI_API_KEY no arquivo .env (copie .env.example para .env) "
            "ou use --inspect-chunks para testar apenas a extração/chunking.",
            file=sys.stderr,
        )
        return 1

    client = create_gemini_client(api_key)
    file_hash = sha256_file(file_path)
    cache_suffix = f"_p{page_range[0]}-{page_range[1]}" if page_range else ""
    cache_path = _cache_path_for(file_hash, f"{embedding_model}{cache_suffix}", args.cache_dir)

    cached = None if (args.no_cache or args.max_pages is not None) else load_index_from_sqlite(cache_path)
    if cached is not None:
        chunks, embeddings = cached
        print(f"Índice carregado do cache SQLite ({cache_path}) — {len(chunks)} chunks prontos.")
    else:
        try:
            t0 = time.perf_counter()
            print("1/3 Extraindo texto (multi-coluna) e tabelas em Markdown...")
            pages = extract_document(file_path, max_pages=args.max_pages, page_range=page_range)
            if not pages:
                print("[ERRO] Nenhum texto útil foi extraído do arquivo.", file=sys.stderr)
                return 1

            print(f"2/3 Executando chunking estrutural ({len(pages)} página(s))...")
            chunks = chunk_pages(pages, file_name=file_path.name)
            tables_count = sum(1 for c in chunks if c.has_table)
            print(f"    -> {len(chunks)} chunks gerados ({tables_count} contendo tabelas).")

            print(f"3/3 Gerando embeddings com '{embedding_model}'...")
            texts_to_embed = [ch.contextualized_text() for ch in chunks]
            embeddings = embed_texts(
                client,
                embedding_model,
                texts_to_embed,
                task_type="RETRIEVAL_DOCUMENT",
                show_progress=True,
            )
            if args.max_pages is None and not args.no_cache:
                save_index_to_sqlite(cache_path, chunks, embeddings)
                print(f"    -> Índice salvo em cache: {cache_path}")
            print(f"Indexação concluída em {time.perf_counter() - t0:.2f}s.")
        except ScannedPDFError as exc:
            print(f"\n[SCANNED_PDF] {exc}", file=sys.stderr)
            return 2
        except Exception as exc:
            print(f"\n[ERRO] Falha durante ingestão: {exc}", file=sys.stderr)
            return 1

    validator = HybridRAGValidator(
        client=client,
        chunks=chunks,
        embeddings=embeddings,
        gemini_model=gemini_model,
        embedding_model=embedding_model,
        top_k_vector=top_k_vector,
        top_k_lexical=top_k_lexical,
        final_top_k=final_top_k,
        rrf_k=rrf_k,
        min_cosine_similarity=min_cosine,
    )

    if args.question:
        validator.answer_stream(args.question)
        return 0

    if args.questions_file:
        if not args.questions_file.exists():
            print(f"[ERRO] Arquivo de perguntas não encontrado: {args.questions_file}", file=sys.stderr)
            return 1
        questions = [
            line.strip()
            for line in args.questions_file.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        for idx, q in enumerate(questions, start=1):
            print(f"\n{'=' * 72}\nPergunta {idx}/{len(questions)}: {q}\n{'=' * 72}")
            validator.answer_stream(q)
        return 0

    # Modo interativo (REPL de mesa)
    print("\nPronto para consultas! Digite sua pergunta sobre as regras (ou 'sair' para encerrar).")
    while True:
        try:
            question = input("\n🎲 Pergunta > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nEncerrando.")
            break
        if not question:
            continue
        if question.lower() in {"sair", "exit", "quit", "q"}:
            break
        validator.answer_stream(question)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
