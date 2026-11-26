from __future__ import annotations

import json
import math
import re
import statistics
import time
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
import threading
from typing import Sequence

import numpy as np

# ============================================================================
# Constantes da Especificação (.specs/02-rag-pipeline.md)
# ============================================================================

MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".html", ".htm", ".md", ".txt"}

TARGET_CHUNK_CHARS = 2400
MAX_CHUNK_CHARS = 3200
MAX_TABLE_CHUNK_CHARS = 6000
CHUNK_OVERLAP_CHARS = 350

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
(Explique condições e exceções em parágrafos curtos, agrupando ideias relacionadas. Reserve listas para etapas em sequência ou alternativas distintas e tabelas para valores comparáveis. Cite cada afirmação com [Arquivo — Pág. X]. Se não houver exceções nos trechos, informe brevemente.)

### Fontes Citadas
(Lista em tópicos no formato: `- **<file_name>** — Seção: *<section_title>* (Pág. <page_number>)`)"""


class DocumentParseError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class PageContent:
    page_number: int
    markdown: str


@dataclass
class ExtractedChunk:
    file_name: str
    page_number: int
    section_title: str
    chunk_index: int
    has_table: bool
    token_count: int
    content: str

    def contextualized_text(self) -> str:
        header = (
            f"[Livro: {self.file_name} | Seção: {self.section_title} | "
            f"Pág. {self.page_number}]"
        )
        return f"{header}\n{self.content}"


@dataclass
class LayoutElement:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    is_table: bool = False


def normalize_file_ext(filename: str) -> str | None:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        return None
    if suffix == ".htm":
        return "html"
    return suffix.lstrip(".")


def clean_hyphenation(text: str) -> str:
    return re.sub(r"([A-Za-zÀ-ÿ])-\n([a-zà-ÿ])", r"\1\2", text)


def table_rows_to_markdown(rows: list[list[str | None]]) -> str:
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


def _bbox_overlap_ratio(
    inner: tuple[float, float, float, float],
    outer: tuple[float, float, float, float],
) -> float:
    ix0 = max(inner[0], outer[0])
    iy0 = max(inner[1], outer[1])
    ix1 = min(inner[2], outer[2])
    iy1 = min(inner[3], outer[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter_area = (ix1 - ix0) * (iy1 - iy0)
    inner_area = max((inner[2] - inner[0]) * (inner[3] - inner[1]), 1e-6)
    return inter_area / inner_area


def _sort_elements_multicolumn(
    elements: list[LayoutElement], page_width: float
) -> list[LayoutElement]:
    if not elements:
        return []

    mid_x = page_width / 2.0
    full_width_threshold = page_width * 0.62
    center_margin = page_width * 0.08

    full_width: list[LayoutElement] = []
    column_elems: list[LayoutElement] = []

    for el in elements:
        width = el.x1 - el.x0
        crosses_center = el.x0 < (mid_x - center_margin) and el.x1 > (
            mid_x + center_margin
        )
        if width >= full_width_threshold or crosses_center:
            full_width.append(el)
        else:
            column_elems.append(el)

    full_width.sort(key=lambda e: (e.y0, e.x0))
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


def _sample_page_indices(total_pages: int, max_samples: int = 20) -> list[int]:
    if total_pages <= max_samples:
        return list(range(total_pages))
    step = (total_pages - 1) / (max_samples - 1)
    return sorted({int(round(i * step)) for i in range(max_samples)})


def validate_pdf_selectable(path: Path) -> int:
    import pymupdf as fitz

    fitz_doc = fitz.open(path)
    try:
        total_pages = len(fitz_doc)
        if total_pages == 0:
            raise DocumentParseError(
                "EMPTY_PDF", "O arquivo PDF está vazio (0 páginas)."
            )

        sample_indices = _sample_page_indices(total_pages, max_samples=20)
        alnum_counts: list[int] = []
        for idx in sample_indices:
            raw_text = fitz_doc[idx].get_text("text") or ""
            alnum_counts.append(sum(1 for ch in raw_text if ch.isalnum()))

        avg_chars = sum(alnum_counts) / len(alnum_counts)
        low_text_ratio = sum(1 for c in alnum_counts if c < 30) / len(alnum_counts)

        if avg_chars < 50 or (low_text_ratio >= 0.80 and avg_chars < 100):
            raise DocumentParseError(
                "SCANNED_PDF",
                "Este PDF parece ser escaneado (somente imagem) e não possui texto selecionável. "
                "Na versão atual, envie um PDF com texto pesquisável ou um arquivo DOCX/MD/TXT.",
            )
        return total_pages
    finally:
        fitz_doc.close()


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
    on_progress: Callable[[int, int], None] | None = None,
) -> tuple[list[PageContent], int]:
    import pdfplumber
    import pymupdf as fitz

    fitz_doc = fitz.open(path)
    plumber_pdf = None
    try:
        total_pages = len(fitz_doc)
        body_font_size = _estimate_body_font_size(fitz_doc)
        pages: list[PageContent] = []

        for page_idx in range(total_pages):
            fitz_page = fitz_doc[page_idx]
            page_width = float(fitz_page.rect.width)
            page_height = float(fitz_page.rect.height)

            elements: list[LayoutElement] = []
            table_bboxes: list[tuple[float, float, float, float]] = []

            # Só aciona pdfplumber em páginas que realmente têm linhas/desenhos vetoriais
            has_table_lines = False
            try:
                has_table_lines = len(fitz_page.get_drawings()) >= 4
            except Exception:
                has_table_lines = True

            found_tables = []
            if has_table_lines:
                if plumber_pdf is None:
                    plumber_pdf = pdfplumber.open(path)
                plumber_page = plumber_pdf.pages[page_idx]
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

            page_dict = fitz_page.get_text("dict")
            for block in page_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                bbox = tuple(float(v) for v in block["bbox"])
                if any(
                    _bbox_overlap_ratio(bbox, tb) > 0.60 for tb in table_bboxes
                ):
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
                            span_sizes.append(
                                float(span.get("size", body_font_size))
                            )
                            total_chars += len(stxt.strip())
                            if int(span.get("flags", 0)) & 16:
                                bold_chars += len(stxt.strip())
                    joined_line = "".join(line_parts).strip()
                    if joined_line:
                        lines_text.append(joined_line)

                raw_block = "\n".join(lines_text).strip()
                if not raw_block:
                    continue

                if (
                    bbox[3] < page_height * 0.05 or bbox[1] > page_height * 0.95
                ) and len(raw_block) <= 60:
                    continue

                cleaned_block = clean_hyphenation(raw_block)
                max_size = max(span_sizes) if span_sizes else body_font_size
                is_mostly_bold = (
                    total_chars > 0 and (bold_chars / total_chars) >= 0.75
                )

                if len(cleaned_block) <= 120 and "\n" not in cleaned_block:
                    if max_size >= body_font_size * 1.45:
                        cleaned_block = f"## {cleaned_block}"
                    elif max_size >= body_font_size * 1.22 or (
                        is_mostly_bold
                        and cleaned_block.isupper()
                        and len(cleaned_block) >= 4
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

            ordered = _sort_elements_multicolumn(elements, page_width)
            page_md = "\n\n".join(el.text for el in ordered).strip()
            if page_md:
                pages.append(
                    PageContent(page_number=page_idx + 1, markdown=page_md)
                )
            if on_progress is not None:
                on_progress(page_idx + 1, total_pages)

        return pages, total_pages
    finally:
        if plumber_pdf is not None:
            plumber_pdf.close()
        fitz_doc.close()


def extract_markdown_or_text(path: Path) -> tuple[list[PageContent], int]:
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raw = path.read_text(encoding="latin-1")

    page_marker_re = re.compile(r"(?:\f|<!--\s*page\s*:\s*(\d+)\s*-->)", re.IGNORECASE)
    if page_marker_re.search(raw):
        parts = re.split(r"\f|<!--\s*page\s*:\s*\d+\s*-->", raw, flags=re.IGNORECASE)
        pages = [
            PageContent(page_number=i + 1, markdown=part.strip())
            for i, part in enumerate(parts)
            if part.strip()
        ]
        if pages:
            return pages, len(pages)

    cleaned = raw.strip()
    return ([PageContent(page_number=1, markdown=cleaned)], 1) if cleaned else ([], 0)


def extract_docx(path: Path) -> tuple[list[PageContent], int]:
    import docx
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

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
    if not full_md:
        return [], 0
    estimated_pages = max(1, math.ceil(len(full_md) / 2500))
    return [PageContent(page_number=1, markdown=full_md)], estimated_pages


def extract_html(path: Path) -> tuple[list[PageContent], int]:
    from bs4 import BeautifulSoup

    raw = path.read_text(encoding="utf-8", errors="replace")
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "noscript"]):
        tag.decompose()

    blocks: list[str] = []
    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "table"]):
        if el.name == "table":
            rows = []
            for tr in el.find_all("tr"):
                cells = [
                    td.get_text(" ", strip=True) for td in tr.find_all(["th", "td"])
                ]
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
    return ([PageContent(page_number=1, markdown=full_md)], 1) if full_md else ([], 0)


def extract_document(
    path: Path,
    file_ext: str,
    on_progress: Callable[[int, int], None] | None = None,
) -> tuple[list[PageContent], int]:
    if file_ext == "pdf":
        return extract_pdf(path, on_progress=on_progress)
    if file_ext in ("md", "txt"):
        return extract_markdown_or_text(path)
    if file_ext == "docx":
        return extract_docx(path)
    if file_ext == "html":
        return extract_html(path)
    raise DocumentParseError(
        "UNSUPPORTED_FILE_TYPE", f"Extensão '{file_ext}' não suportada."
    )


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
    if len(table_md) <= max_chars:
        return [table_md]
    lines = table_md.splitlines()
    if len(lines) < 3:
        return [table_md]

    header_block = f"{lines[0]}\n{lines[1]}"
    parts: list[str] = []
    current_lines = [header_block]
    current_len = len(header_block)

    for row in lines[2:]:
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


def chunk_pages(pages: list[PageContent], file_name: str) -> list[ExtractedChunk]:
    chunks: list[ExtractedChunk] = []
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
            ExtractedChunk(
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
            space_idx = tail.find(" ")
            overlap_text = (
                tail[space_idx + 1 :].strip() if space_idx != -1 else tail.strip()
            )
        buffer = []
        buffer_has_table = False
        return overlap_text

    for page in pages:
        for unit in _split_page_into_units(page.markdown):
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
                if (
                    current_len > 0
                    and (current_len + len(unit) + 2) > MAX_CHUNK_CHARS
                    and not (len(buffer) == 1 and _is_heading(buffer[0]) is not None)
                ):
                    flush(apply_overlap_source=False)
                    buffer_page = page.page_number
                    buffer_section = current_section
                buffer.append(unit)
                buffer_has_table = True
                if sum(len(x) for x in buffer) >= TARGET_CHUNK_CHARS:
                    flush(apply_overlap_source=False)
                continue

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
# BM25 Lexical (para fallback SQLite) & Embeddings Gemini
# ============================================================================

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", text.lower())
    ascii_text = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return _TOKEN_RE.findall(ascii_text)


class BM25Index:
    """Índice BM25 pré-tokenizado em memória para buscas lexicais em <2ms."""

    def __init__(
        self,
        docs: Sequence[tuple[str, str]],
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.doc_freqs: list[Counter[str]] = []
        self.doc_lens: list[int] = []
        df: Counter[str] = Counter()

        for section_title, content in docs:
            title_tokens = tokenize(section_title)
            body_tokens = tokenize(content)
            tokens = title_tokens + title_tokens + body_tokens
            tf = Counter(tokens)
            self.doc_freqs.append(tf)
            self.doc_lens.append(len(tokens))
            for term in tf:
                df[term] += 1

        num_docs = len(docs)
        self.avg_dl = (sum(self.doc_lens) / num_docs) if num_docs else 1.0
        self.idf = {
            term: math.log(1.0 + (num_docs - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def rank(
        self,
        query: str,
        top_k: int = 20,
        allowed_indices: set[int] | None = None,
    ) -> list[tuple[int, float]]:
        q_tokens = tokenize(query)
        if not q_tokens or not self.doc_freqs:
            return []

        k1 = self.k1
        b = self.b
        avg_dl = self.avg_dl
        idf = self.idf
        scores: list[tuple[int, float]] = []

        indices = allowed_indices if allowed_indices is not None else range(len(self.doc_freqs))
        for idx in indices:
            tf = self.doc_freqs[idx]
            dl = self.doc_lens[idx]
            score = 0.0
            for term in q_tokens:
                freq = tf.get(term, 0)
                if freq == 0:
                    continue
                denom = freq + k1 * (1.0 - b + b * (dl / avg_dl))
                score += idf.get(term, 0.0) * (freq * (k1 + 1.0)) / denom
            if score > 0.0:
                scores.append((idx, score))

        scores.sort(key=lambda item: item[1], reverse=True)
        return scores[:top_k]


def bm25_rank(
    query: str,
    docs: Sequence[tuple[str, str]],
    top_k: int = 20,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[tuple[int, float]]:
    if not docs:
        return []
    return BM25Index(docs, k1=k1, b=b).rank(query, top_k=top_k)


def _parse_retry_delay_seconds(exc: Exception, default: float = 20.0) -> float:
    msg = str(exc)
    m = re.search(r"retry in (\d+(?:\.\d+)?)s", msg, re.IGNORECASE)
    if m:
        return max(float(m.group(1)) + 2.0, 5.0)
    m2 = re.search(r"'retryDelay':\s*'(\d+(?:\.\d+)?)s'", msg)
    if m2:
        return max(float(m2.group(1)) + 2.0, 5.0)
    return default


def create_gemini_client(
    api_key: str,
    *,
    timeout_ms: int | None = None,
    retry_attempts: int | None = None,
):
    from google import genai
    from google.genai import types

    if not api_key or api_key == "sua_chave_aqui":
        raise DocumentParseError(
            "GEMINI_API_KEY_MISSING",
            "GEMINI_API_KEY não configurada no arquivo .env do servidor.",
        )

    http_kwargs: dict[str, object] = {}
    if timeout_ms is not None:
        http_kwargs["timeout"] = max(10000, int(timeout_ms))
    if retry_attempts is not None:
        http_kwargs["retry_options"] = types.HttpRetryOptions(
            attempts=max(1, int(retry_attempts))
        )

    if http_kwargs:
        return genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(**http_kwargs),
        )
    return genai.Client(api_key=api_key)


def embed_texts(
    client,
    model: str,
    texts: list[str],
    task_type: str,
    embedding_dim: int = 768,
    batch_size: int = 15,
    max_workers: int = 1,
    inter_batch_delay: float = 2.0,
    max_attempts: int = 10,
    on_progress: Callable[[int, int, int, int], None] | None = None,
    on_rate_limit: Callable[[int, int, float, int, int], None] | None = None,
) -> np.ndarray:
    from google.genai import types

    total = len(texts)
    if total == 0:
        return np.empty((0, embedding_dim), dtype=np.float32)

    batches = [texts[i : i + batch_size] for i in range(0, total, batch_size)]
    total_batches = len(batches)
    progress_lock = threading.Lock()
    done_count = 0
    done_batches = 0

    if on_progress is not None:
        on_progress(0, total, 1, total_batches)

    def _embed_single_batch(batch_index: int, batch: list[str]) -> tuple[int, list[list[float]]]:
        nonlocal done_count, done_batches
        for attempt in range(1, max_attempts + 1):
            try:
                resp = client.models.embed_content(
                    model=model,
                    contents=batch,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=embedding_dim,
                    ),
                )
                batch_vectors = [list(emb.values) for emb in resp.embeddings]
                with progress_lock:
                    done_count += len(batch)
                    done_batches += 1
                    current_done = done_count
                    current_batches = done_batches
                if on_progress is not None:
                    on_progress(current_done, total, current_batches, total_batches)
                return batch_index, batch_vectors
            except Exception as exc:
                err_str = str(exc)
                if ("429" in err_str or "RESOURCE_EXHAUSTED" in err_str) and attempt < max_attempts:
                    delay = _parse_retry_delay_seconds(exc)
                    with progress_lock:
                        current_done = done_count
                    if on_rate_limit is not None:
                        on_rate_limit(attempt, max_attempts, delay, current_done, total)
                    time.sleep(delay)
                    continue
                raise DocumentParseError(
                    "EMBEDDING_FAILED",
                    f"Falha ao gerar embeddings na Gemini API: {exc}",
                ) from exc

        raise DocumentParseError(
            "EMBEDDING_FAILED",
            "Falha ao gerar embeddings na Gemini API após múltiplas tentativas.",
        )

    ordered_results: list[list[list[float]] | None] = [None] * total_batches
    worker_count = min(max(1, max_workers), total_batches)

    if worker_count == 1:
        for idx, batch in enumerate(batches):
            b_idx, vecs = _embed_single_batch(idx, batch)
            ordered_results[b_idx] = vecs
            if inter_batch_delay > 0 and idx < total_batches - 1:
                time.sleep(inter_batch_delay)
    else:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = [
                executor.submit(_embed_single_batch, idx, batch)
                for idx, batch in enumerate(batches)
            ]
            for fut in as_completed(futures):
                b_idx, vecs = fut.result()
                ordered_results[b_idx] = vecs

    vectors: list[list[float]] = []
    for batch_vecs in ordered_results:
        if batch_vecs is not None:
            vectors.extend(batch_vecs)

    return np.asarray(vectors, dtype=np.float32)


# ============================================================================
# Groq Backup LLM (OpenAI-compatible SSE Streaming + filtro <think>)
# ============================================================================


class _ThinkTagFilter:
    """Remove blocos <think>...</think> em streaming sem atrasar tokens normais."""

    _OPEN = "<think>"
    _CLOSE = "</think>"

    def __init__(self) -> None:
        self._in_think = False
        self._buffer = ""
        self._leading_strip = True

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        self._buffer += chunk
        out_parts: list[str] = []

        while self._buffer:
            if self._in_think:
                end_idx = self._buffer.find(self._CLOSE)
                if end_idx != -1:
                    self._buffer = self._buffer[end_idx + len(self._CLOSE) :]
                    self._in_think = False
                    self._leading_strip = True
                    continue
                # Mantém apenas o sufixo que pode formar "</think>"
                keep = len(self._CLOSE) - 1
                if len(self._buffer) > keep:
                    self._buffer = self._buffer[-keep:]
                break
            else:
                start_idx = self._buffer.find(self._OPEN)
                if start_idx != -1:
                    before = self._buffer[:start_idx]
                    if before:
                        out_parts.append(before)
                    self._buffer = self._buffer[start_idx + len(self._OPEN) :]
                    self._in_think = True
                    continue

                # Verifica se o final do buffer pode ser prefixo parcial de "<think>"
                partial = 0
                max_check = min(len(self._buffer), len(self._OPEN) - 1)
                for n in range(max_check, 0, -1):
                    if self._OPEN.startswith(self._buffer[-n:]):
                        partial = n
                        break
                emit = self._buffer[:-partial] if partial else self._buffer
                self._buffer = self._buffer[-partial:] if partial else ""
                if emit:
                    out_parts.append(emit)
                break

        result = "".join(out_parts)
        if self._leading_strip and result:
            result = result.lstrip("\r\n ")
            if result:
                self._leading_strip = False
        return result

    def flush(self) -> str:
        if self._in_think or not self._buffer:
            self._buffer = ""
            return ""
        rem = self._buffer
        self._buffer = ""
        if self._leading_strip:
            rem = rem.lstrip("\r\n ")
        return rem


def stream_groq_chat(
    *,
    api_key: str,
    model: str,
    base_url: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.1,
    top_p: float = 0.85,
    max_tokens: int = 1024,
    timeout_seconds: float = 15.0,
    session=None,
) -> Iterator[str]:
    """Faz streaming de tokens via Groq API (OpenAI-compatible)."""
    import requests

    if not api_key:
        raise RuntimeError("GROQ_API_KEY não configurada.")

    url = f"{base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    base_payload: dict[str, object] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "top_p": top_p,
        "max_tokens": max_tokens,
        "stream": True,
    }

    is_qwen = "qwen" in model.lower()
    payload = dict(base_payload)
    if is_qwen:
        payload["reasoning_effort"] = "none"
        payload["reasoning_format"] = "hidden"

    requester = session if session is not None else requests

    def _open_stream(req_payload: dict[str, object]):
        return requester.post(
            url,
            headers=headers,
            json=req_payload,
            stream=True,
            timeout=(3.0, timeout_seconds),
        )

    resp = _open_stream(payload)
    try:
        # Se o modelo rejeitar reasoning_effort/reasoning_format (HTTP 400), tenta sem eles
        if resp.status_code == 400 and is_qwen:
            resp.close()
            resp = _open_stream(base_payload)

        if resp.status_code >= 400:
            resp.encoding = "utf-8"
            err_body = resp.text[:400]
            raise RuntimeError(
                f"Groq API retornou HTTP {resp.status_code}: {err_body}"
            )

        resp.encoding = "utf-8"
        think_filter = _ThinkTagFilter()
        for raw_line in resp.iter_lines(decode_unicode=False):
            if not raw_line:
                continue
            line = (
                raw_line.decode("utf-8", errors="replace").strip()
                if isinstance(raw_line, (bytes, bytearray))
                else str(raw_line).strip()
            )
            if not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if data_str == "[DONE]":
                break
            try:
                event_obj = json.loads(data_str)
            except json.JSONDecodeError:
                continue
            choices = event_obj.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            content = delta.get("content")
            if content:
                cleaned = think_filter.feed(content)
                if cleaned:
                    yield cleaned

        tail = think_filter.flush()
        if tail:
            yield tail
    finally:
        resp.close()
