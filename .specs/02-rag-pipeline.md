# 02 — Pipeline de RAG (Ingestão, Chunking, Busca Híbrida e Grounding Estrito)

Este documento especifica todas as etapas do pipeline de RAG do **sempausa-rpg (V1 MVP)**, desenhado especificamente para lidar com a complexidade tipográfica de livros de RPG de mesa (múltiplas colunas, tabelas de dano/armas/magias, caixas laterais e termos técnicos exatos).

---

## 1. Visão Geral do Pipeline

```mermaid
flowchart TD
    A["Arquivo Enviado (PDF/DOCX/HTML/MD/TXT)"] --> B["Validação (Extensão, Tamanho <= 50MB, Hash)"]
    B --> C{"É PDF?"}
    C -- Sim --> D["Detecção de PDF Escaneado"]
    D -- Escaneado --> E["Erro 422: SCANNED_PDF"]
    D -- Texto Selecionável --> F["Extração Multi-Coluna (PyMuPDF) + Tabelas (pdfplumber)"]
    C -- Não --> G["Extração Estruturada (python-docx / BeautifulSoup / MD)"]
    F --> H["Normalização por Página em Markdown"]
    G --> H
    H --> I["Chunking Estrutural (Preservação de Tabelas e Seções)"]
    I --> J["Embeddings em Lote (text-embedding-004, task_type=RETRIEVAL_DOCUMENT)"]
    J --> K["Persistência no PostgreSQL (pgvector + tsvector)"]
```

---

## 2. Regras de Extração de Documentos

### 2.1. Limites de Entrada (V1)
* **Extensões permitidas:** `.pdf`, `.docx`, `.html`, `.htm`, `.md`, `.txt`
* **Tamanho máximo por arquivo:** `50 MB` (`52_428_800` bytes)
* **Privacidade:** O arquivo bruto é processado em arquivo temporário e **descartado imediatamente** após a extração e indexação dos chunks. Nunca é exposto para download.

### 2.2. Detecção de PDF Escaneado (Antes da Indexação)
Antes de extrair tabelas ou gerar embeddings, o sistema executa uma checagem rápida com `PyMuPDF` (`fitz`) nas primeiras `min(total_pages, 20)` páginas (ou amostragem distribuída: início, meio e fim se o livro tiver > 20 páginas):

1. Para cada página amostrada, extrair texto puro (`page.get_text("text").strip()`).
2. Calcular:
   * `avg_chars_per_page`: média de caracteres alfanuméricos extraídos por página amostrada.
   * `low_text_ratio`: proporção de páginas amostradas com menos de `30` caracteres alfanuméricos.
3. **Critério de Rejeição (`SCANNED_PDF`):**
   * Se `total_pages == 0`, rejeitar como `EMPTY_PDF`.
   * Se `avg_chars_per_page < 50` **OU** (`low_text_ratio >= 0.80` e `avg_chars_per_page < 100`), abortar imediatamente o processamento e marcar o documento com:
     * `status = 'error'`
     * `error_code = 'SCANNED_PDF'`
     * `error_message = 'Este PDF parece ser escaneado (somente imagem) e não possui texto selecionável. Na versão atual, envie um PDF com texto pesquisável ou um arquivo DOCX/MD/TXT.'`

### 2.3. Extração de PDF Multi-Coluna e Preservação de Tabelas
Livros de RPG frequentemente usam **layout em 2 ou 3 colunas** com **tabelas** que ocupam uma coluna ou a largura inteira da página. A leitura ingênua linha a linha mistura a coluna esquerda com a direita.

**Estratégia obrigatória por página (`PyMuPDF` + `pdfplumber`):**

1. **Detecção e Extração de Tabelas (`pdfplumber`):**
   * Executar `plumber_page.find_tables()` com estratégia primária por linhas (`vertical_strategy="lines"`, `horizontal_strategy="lines"`), com fallback para texto alinhado quando houver bordas explícitas parciais.
   * Para cada tabela válida (`>= 2` linhas e `>= 2` colunas, sem ser bloco vazio):
     * Guardar sua bounding box `(x0, top, x1, bottom)`.
     * Converter para **Markdown Pipe Table** limpa (escapando `|` internos, normalizando quebras de linha em células com espaço e garantindo linha separadora `| --- | --- |`).
2. **Extração de Blocos de Texto sem Duplicar Tabelas (`PyMuPDF`):**
   * Extrair blocos com `page.get_text("dict", sort=False)` (preservando `bbox`, `lines`, `spans`, `font_size`, `flags`).
   * **Filtrar cabeçalhos/rodapés repetitivos** (ex.: faixa superior `< 5%` e inferior `> 95%` da altura da página contendo apenas número de página ou título curto repetido).
   * **Descartar blocos de texto cujo centro ou > 60% da área esteja contido na `bbox` de uma tabela já extraída** (evita texto duplicado e quebrado).
   * **Detecção de Títulos (`section_title`):** Comparar o `font_size` do span com a mediana de tamanho de fonte do documento (`body_font_size`). Blocos curtos (`<= 120` chars) com `font_size >= body_font_size * 1.25` (ou negrito em caixa alta isolado) são marcados como cabeçalhos Markdown (`## Título` ou `### Subtítulo`).
3. **Ordenação Multi-Coluna (XY-Cut / Coluna-Primeiro):**
   * Calcular o ponto médio horizontal da página (`mid_x = page_width / 2`).
   * Classificar cada elemento (bloco de texto ou tabela) como:
     * **Full-width** (largura `> 0.62 * page_width`, atravessando o centro da página — ex.: título de capítulo ou tabela larga).
     * **Coluna Esquerda** (`x1 <= mid_x + 0.08 * page_width`).
     * **Coluna Direita** (`x0 >= mid_x - 0.08 * page_width`).
   * Dividir a página em **faixas horizontais (bands)** separadas por elementos *full-width*. Dentro de cada faixa:
     1. Emitir todos os elementos da **Coluna Esquerda** ordenados por `y0` (topo → base).
     2. Emitir todos os elementos da **Coluna Direita** ordenados por `y0` (topo → base).
   * Em seguida emitir o elemento *full-width* e passar para a próxima faixa.
4. **Limpeza de Hifenização:**
   * Unir palavras quebradas por hífen no fim de linha (`"ata-\nque"` → `"ataque"`), preservando listas (`- item`) e tabelas Markdown.

### 2.4. Outros Formatos
* **DOCX (`python-docx`):** Percorrer parágrafos e tabelas na ordem exata do XML do documento (`doc.element.body`), convertendo estilos `Heading 1..4` para `#..####` e tabelas para Markdown Pipe Table. `page_number` = `1` (ou estimado a cada ~2500 caracteres se não houver quebras explícitas).
* **HTML (`BeautifulSoup`):** Remover `<script>`, `<style>`, `<nav>`, `<footer>`; converter `<h1>..<h4>`, `<p>`, `<ul>/<ol>`, `<table>` para Markdown estruturado.
* **MD / TXT:** Ler em UTF-8 (fallback `latin-1`). Detectar cabeçalhos Markdown (`#`, `##`, `###`) para atualizar `section_title`; se houver marcadores de página explícitos (`<!-- page: X -->` ou `\f`), incrementar `page_number`, senão `page_number = 1`.

---

## 3. Estratégia de Chunking Estrutural

O objetivo do chunking é nunca mutilar uma regra, stat block, magia ou tabela de consulta no meio.

### 3.1. Parâmetros de Chunking
* **Tamanho alvo (`TARGET_CHUNK_CHARS`):** `2400` caracteres (~600 tokens)
* **Tamanho máximo de texto corrido (`MAX_CHUNK_CHARS`):** `3200` caracteres (~800 tokens)
* **Tamanho máximo indivisível para tabelas (`MAX_TABLE_CHUNK_CHARS`):** `6000` caracteres (~1500 tokens). Se uma tabela gigante ultrapassar `6000` chars, ela é dividida **por linhas**, repetindo obrigatoriamente o **cabeçalho da tabela (`| Col1 | Col2 |` + `| --- | --- |`)** no início de cada sub-chunk.
* **Overlap (`CHUNK_OVERLAP_CHARS`):** `350` caracteres (~90 tokens) aplicado **apenas** entre chunks contínuos de texto corrido dentro da mesma seção (nunca duplica tabelas inteiras no overlap).

### 3.2. Regras de Divisão (Hierarquia)
1. **Rastreamento de Contexto:** Manter `current_section_title` atualizado a cada cabeçalho (`#`, `##`, `###`) encontrado ao longo das páginas (carregando o título da página anterior quando uma seção continua na página seguinte).
2. **Unidades Atômicas:** Antes de agrupar, segmentar o Markdown da página em unidades lógicas:
   * Cabeçalho (`# ...`)
   * Tabela Markdown completa (`| ... |\n| --- |\n...`)
   * Bloco de regra/magia ou parágrafo
3. **Agrupamento:**
   * Um novo cabeçalho de nível superior (`#` ou `##`) encerra o chunk atual (desde que o chunk atual tenha `>= 400` chars) e inicia um novo chunk com o novo `section_title`.
   * Se adicionar a próxima unidade atômica (especialmente uma **tabela**) ultrapassar `MAX_CHUNK_CHARS`, fechar o chunk anterior e colocar a tabela inteira no novo chunk (precedida por um breve cabeçalho contextual `Seção: <section_title>`).
   * Prefixar cada chunk armazenado/embeddado com cabeçalho contextual leve (`[Livro: <file_name> | Seção: <section_title> | Pág. <page_number>]`) melhora significativamente o recall semântico.

### 3.3. Metadados Obrigatórios por Chunk
| Campo | Tipo | Descrição |
| :--- | :--- | :--- |
| `workspace_id` | `UUID` | Isolamento da sessão/mesa |
| `document_id` | `UUID` | Referência ao arquivo de origem |
| `file_name` | `str` | Nome original do arquivo (ex: `Tormenta20_JdA.pdf`) |
| `page_number` | `int` | Página inicial do chunk no documento original |
| `section_title` | `str` | Título da seção/capítulo ativo |
| `chunk_index` | `int` | Índice sequencial (0..N-1) dentro do documento |
| `has_table` | `bool` | Indica se o chunk contém tabela Markdown |
| `token_count` | `int` | Estimativa de tokens (`len(content) // 4`) |

---

## 4. Parâmetros de Busca Híbrida e Gate de Confiança

### 4.1. Embeddings da Consulta
* **Modelo:** `EMBEDDING_MODEL` (padrão `.env`: `gemini-embedding-001`, com `output_dimensionality=768`).
* **Task Types (Gemini):**
  * Indexação de chunks: `RETRIEVAL_DOCUMENT`
  * Pergunta do usuário: `RETRIEVAL_QUERY`

### 4.2. Parâmetros de Recuperação (RRF)
| Parâmetro | Valor Padrão | Justificativa |
| :--- | :---: | :--- |
| `TOP_K_VECTOR` | `20` | Amplo recall semântico (sinônimos e perguntas em linguagem natural) |
| `TOP_K_LEXICAL` | `20` | Precisão exata para nomes de magias, condições, talentos e siglas (`CA`, `CD`, `RD`) |
| `RRF_K` | `60` | Constante padrão da literatura para suavizar discrepâncias de escala entre ranks |
| `FINAL_TOP_K` | `6` (até `8`) | Contexto suficiente para regras + exceções sem estourar latência (< 2s TTFT) |

### 4.3. Gate de Confiança Mínima (Anti-Alucinação Pré-LLM)
Antes de invocar o LLM, verificar os chunks retornados pelo RRF:

1. Se **nenhum chunk** for retornado → responder imediatamente com a recusa padronizada (sem gastar tokens de LLM).
2. Filtrar chunks com relevância muito baixa: manter apenas chunks que satisfaçam **pelo menos um** dos critérios:
   * `cosine_similarity >= MIN_COSINE_SIMILARITY` (padrão: `0.45`)
   * **OU** `lexical_score > 0.0` (match exato de termo na busca FTS/BM25).
3. Se o **melhor** chunk tiver `cosine_similarity < 0.45` **E** `lexical_score == 0.0`, acionar o **short-circuit de recusa imediata**:
   > *"Não encontrei informações suficientes sobre isso nos livros carregados nesta mesa."*

---

## 5. System Prompt de Grounding Estrito (Exato)

### Configurações de Geração (Gemini)
* **Modelo:** `GEMINI_MODEL` (padrão `.env`: `gemini-3.5-flash-lite`)
* **Temperature:** `0.1` (baixa criatividade, máxima fidelidade textual)
* **Top-P:** `0.85`
* **Max Output Tokens:** `1024`

### System Prompt

```text
Você é o assistente de regras do sempausa-rpg, projetado para ajudar mestres e jogadores de RPG de mesa a consultar regras em poucos segundos durante uma sessão ao vivo.

REGRAS ABSOLUTAS (INVIOLÁVEIS):
1. FONTE ÚNICA DE VERDADE: Responda EXCLUSIVAMENTE com base nos <TRECHOS_DO_LIVRO> fornecidos abaixo.
2. ZERO ALUCINAÇÃO / ZERO CONHECIMENTO EXTERNO: NUNCA use conhecimento prévio sobre D&D, Tormenta, Pathfinder, Ordem Paranormal ou qualquer outro sistema de RPG, mesmo que você reconheça o livro. Se uma regra, número, dado, custo, condição ou exceção NÃO estiver explicitamente escrita nos trechos fornecidos, NÃO complete nem suponha.
3. RECUSA EXPLÍCITA: Se os trechos fornecidos não contiverem a resposta para a pergunta do usuário, responda APENAS:
   "### Resumo Direto (TL;DR)\nNão encontrei essa regra nos documentos carregados nesta mesa.\n\n### Detalhes / Exceções\nOs trechos recuperados dos arquivos enviados não mencionam essa mecânica ou termo. Verifique se o livro correto foi carregado ou tente reformular com o termo exato usado no sistema.\n\n### Fontes Citadas\nNenhuma fonte aplicável encontrada."
4. CITAÇÃO OBRIGATÓRIA: Toda afirmação de regra deve citar a fonte exata no formato [Nome do Arquivo — Pág. X] usando apenas os metadados presentes nos trechos.
5. TABELAS E NÚMEROS: Preserve fielmente valores numéricos, fórmulas de dados (ex: 1d20, 2d6+3), custos e modificadores exatamente como constam nos trechos. Se houver tabela relevante, reproduza apenas as linhas pertinentes em Markdown.
6. TOM DE MESA: Seja direto, claro, escaneável e objetivo em Português (pt-BR) — o mestre está com jogadores esperando.

FORMATO OBRIGATÓRIO DA RESPOSTA (use exatamente estes três títulos Markdown):

### Resumo Direto (TL;DR)
(1 a 3 frases curtas e diretas resolvendo a dúvida imediatamente para destravar a mesa.)

### Detalhes / Exceções
(Explique condições e exceções em parágrafos curtos, agrupando ideias relacionadas. Reserve listas para etapas em sequência ou alternativas distintas e tabelas para valores comparáveis. Cite cada afirmação com [Arquivo — Pág. X]. Se não houver exceções nos trechos, informe brevemente.)

### Fontes Citadas
(Lista em tópicos no formato: `- **<file_name>** — Seção: *<section_title>* (Pág. <page_number>)`)
```

### Template da Mensagem do Usuário (`user_prompt`)

```text
<TRECHOS_DO_LIVRO>
[TRECHO 1 | Arquivo: {file_name} | Seção: {section_title} | Página: {page_number}]
{content}

[TRECHO 2 | Arquivo: {file_name} | Seção: {section_title} | Página: {page_number}]
{content}
...
</TRECHOS_DO_LIVRO>

<PERGUNTA_DA_MESA>
{question}
</PERGUNTA_DA_MESA>

Responda seguindo estritamente o formato obrigatório e utilizando apenas os trechos acima.
```
