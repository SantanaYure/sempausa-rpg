# Planejamento da Versão 1 (MVP) — sempausa-rpg

> **Slogan:** *Sem pausa em suas sessões.*  
> **Objetivo da V1:** Validar a proposta central de valor — permitir que mestres e jogadores carreguem livros de regras e obtenham respostas rápidas, precisas e auditáveis durante a sessão, sem fricção de cadastro.

---

## 1. Escopo da V1 (Corrigindo os Pontos Críticos)

### O que ENTRA na V1
* **Upload de documentos:** Suporte a `PDF` (foco principal), `HTML` e `MD/TXT` (ideal para regras da casa / *homebrew*).
* **Múltiplos documentos por sessão:** Embora o fluxo incentive subir o livro principal rapidamente, o modelo de dados já suporta múltiplos arquivos na mesma sessão (ex.: Livro Básico + Regras da Casa), evitando retrabalho na V2.
* **Ingestão otimizada para livros de RPG:** Leitura sensível a múltiplas colunas e preservação de tabelas em formato estruturado (Markdown).
* **Detecção de PDF escaneado:** Se o PDF for apenas imagem (sem texto selecionável), o sistema avisa claramente o usuário em vez de indexar lixo ou falhar silenciosamente.
* **RAG com Busca Híbrida + Grounding Estrito:**
  * Combinação de busca semântica (vetores) + busca exata por palavras-chave (BM25 / Full-Text) para acertar nomes de magias, condições e siglas.
  * Resposta baseada **exclusivamente** nos arquivos carregados, com recusa explícita caso a regra não exista no material.
* **Resposta desenhada para uso em mesa:**
  * Entrega via **streaming (SSE)** para reduzir a espera percebida.
  * Estrutura fixa: **Resumo Direto (TL;DR)** + **Detalhes / Exceções** + **Fontes citadas (arquivo, seção e página)** com trecho original expansível.
* **Histórico e continuidade sem login:**
  * `localStorage` armazena um `workspace_id` anônimo, o histórico de pesquisas e os metadados dos arquivos.
  * O índice processado permanece salvo no backend vinculado ao `workspace_id` (com expiração por inatividade, ex.: 30 dias), evitando reenviar e reprocessar o livro a cada recarregamento de página.

### O que FICA FORA da V1 (Reservado para V2+)
* Suporte ao formato `.doc` legado (binário pré-2007).
* OCR pesado para PDFs escaneados.
* Cadastro de usuários, login, convites e mesas compartilhadas.
* Banco de histórico sincronizado entre dispositivos.
* Entrada por voz.

---

## 2. Arquitetura e Fluxo de Dados

```mermaid
flowchart LR
    subgraph Frontend["Frontend (React + TS + React Router)"]
        UI["Interface de Mesa (Dark Mode / Mobile-First)"]
        LS["localStorage (workspace_id + histórico)"]
    end

    subgraph Backend["Backend (Python + FastAPI)"]
        API["API REST + SSE Streaming"]
        Ingest["Pipeline de Ingestão (Layout Parser + Chunking)"]
        Retriever["Busca Híbrida (Vetorial + Palavra-chave + RRF)"]
        Prompt["Orquestrador RAG (Grounding Estrito)"]
    end

    subgraph Data["Dados & IA"]
        DB["PostgreSQL + pgvector + FTS"]
        LLM["Gemini API (Flash-Lite + Embeddings)"]
    end

    UI <--> LS
    UI -- "Upload (PDF/DOCX/HTML/MD)" --> API
    API --> Ingest
    Ingest --> LLM
    Ingest --> DB

    UI -- "Pergunta (SSE)" --> API
    API --> Retriever
    Retriever <--> DB
    Retriever --> Prompt
    Prompt <--> LLM
    Prompt -- "Stream: TL;DR + Regra + Citações" --> UI
```

### Decisões Arquiteturais-Chave
1. **PostgreSQL com `pgvector` + Full-Text Search (FTS):**
   * Resolve busca vetorial e busca por palavra-chave no mesmo banco.
   * Elimina a necessidade de manter dois bancos separados e já deixa a infraestrutura pronta para adicionar `users`, `tables` (mesas) e `query_history` na V2.
2. **Privacidade e Direitos Autorais desde o início:**
   * Os arquivos originais não precisam ficar disponíveis para download. Após a extração e indexação dos chunks com metadados (página/seção), o arquivo bruto pode ser descartado ou mantido privado sem rota de exposição.
3. **Configuração flexível do modelo Gemini:**
   * O identificador do modelo **Gemini Flash-Lite** (versão vigente na API) e do modelo de embeddings devem ficar em variáveis de ambiente, permitindo atualização sem alterar código.

---

## 3. Detalhamento do Pipeline de RAG

### 3.1. Ingestão (Processamento de Livros)
1. **Validação:** Verificar extensão (`pdf`, `docx`, `html`, `md`, `txt`) e limite de tamanho (ex.: até 50 MB por arquivo na V1).
2. **Extração com preservação de layout:**
   * Usar parser preparado para colunas e tabelas (ex.: `Docling` ou `PyMuPDF` + `pdfplumber`) convertendo o conteúdo para Markdown estruturado por página.
   * Verificar densidade de texto extraído para identificar PDFs escaneados e retornar erro amigável.
3. **Chunking Estrutural:**
   * Dividir respeitando títulos/seções e mantendo tabelas inteiras sempre que possível (evitando quebrar magias, talentos ou tabelas de dano ao meio).
   * Aplicar pequeno *overlap* entre chunks contínuos.
4. **Metadados obrigatórios por chunk:**
   * `workspace_id`, `document_id`, `file_name`, `page_number`, `section_title`, `content`, `embedding`.
5. **Processamento com status:**
   * O upload retorna imediatamente um `job_id` / status (`processando` → `pronto` / `erro`) para o frontend exibir progresso sem travar a requisição HTTP.

### 3.2. Consulta (Busca + Geração)
1. **Busca Híbrida:**
   * Executar busca semântica (`pgvector`) + busca lexical (`tsvector` / BM25 em português/inglês).
   * Combinar os resultados com **Reciprocal Rank Fusion (RRF)** e selecionar os *top-K* trechos mais relevantes.
2. **Filtro de Confiança:**
   * Se nenhum trecho atingir relevância mínima, responder imediatamente informando que a regra não foi encontrada nos documentos carregados (economiza tokens e evita alucinação).
3. **Prompt de Grounding Estrito:**
   * Instruir o modelo a usar **apenas** os trechos fornecidos.
   * Exigir formato padronizado:
     * **Resposta Rápida:** 1 a 3 linhas diretas para destravar a mesa.
     * **Detalhes da Regra:** exceções, modificadores, tabelas ou passos.
     * **Fontes:** lista de `[Nome do Arquivo — Pág. X]` vinculadas aos trechos recuperados.
4. **Streaming (SSE):**
   * Enviar os tokens conforme são gerados e, ao final do stream, enviar o payload estruturado com as citações (página + trecho original) para renderização no card.

---

## 4. Telas e Experiência do Usuário (V1)

Usando **React + TypeScript + React Router**, a V1 terá um fluxo enxuto de 2 rotas principais:

| Rota | Tela | Responsabilidades |
| :--- | :--- | :--- |
| `/` | **Biblioteca da Sessão** | Área de upload (drag-and-drop), lista de arquivos carregados com status de indexação, opção de remover arquivo e botão direto *"Ir para a Mesa"*. Se já houver arquivos prontos, permite ir direto para a consulta. |
| `/consulta` | **Tela de Consulta em Mesa** | Campo de busca em destaque (atalho `/` ou `Ctrl+K`), seletor opcional de filtro por livro, área de resposta em streaming com seções (*Resumo*, *Detalhes*, *Fontes expansíveis*) e painel/gaveta de **Histórico** (salvo no `localStorage`, clicável para reabrir respostas instantaneamente sem gastar IA). |

**Diretrizes de UI para RPG:**
* **Dark mode por padrão** (uso confortável em sessões noturnas ou atrás do escudo do mestre).
* **Mobile-first / Responsivo** (funcionar bem tanto no notebook quanto no celular/tablet).
* **Ações rápidas no histórico:** buscar no histórico local, fixar regras frequentes (ex.: *Agarrar*, *Queda*, *Ataque de Oportunidade*) e limpar histórico.

---

## 5. Stack Tecnológica Consolidada (V1)

| Camada | Tecnologia | Papel |
| :--- | :--- | :--- |
| **Frontend** | React + TypeScript + React Router | SPA rápida, tipada e responsiva |
| **Estado Local** | `localStorage` | `workspace_id`, histórico de consultas e regras fixadas |
| **Backend** | Python + FastAPI | API REST, upload assíncrono e streaming SSE |
| **Parsing de Documentos** | PyMuPDF / Docling (PDF), `python-docx`, `BeautifulSoup` | Extração limpa preservando colunas, seções e tabelas |
| **Banco & Busca** | PostgreSQL + `pgvector` + FTS | Armazenamento de metadados, vetores e busca híbrida |
| **IA (LLM & Embeddings)** | Google Gemini API (família Flash-Lite + Embedding) | Geração rápida, barata e embeddings para RAG |

---

## 6. Plano de Execução por Fases

### Fase 1 — Validação do Coração (RAG & PDFs Reais)
> [!IMPORTANT]
> Não construa telas antes de validar que o RAG acerta regras reais de livros complexos.

* Selecionar 2 ou 3 PDFs reais de RPG com layouts diferentes (ex.: 2 colunas, tabelas de armas/magias, caixas laterais).
* Montar um conjunto de 15–20 perguntas reais de mesa (incluindo 3 perguntas propositalmente **ausentes** do livro para testar anti-alucinação).
* Testar o parser escolhido, ajustar chunking e validar busca híbrida + prompt com citações de página.

### Fase 2 — Backend Core (FastAPI + PostgreSQL)
* Configurar banco com `pgvector` e tabelas mínimas (`workspaces`, `documents`, `chunks`).
* Implementar endpoints:
  * Criação/recuperação de `workspace_id`.
  * Upload de arquivo + processamento em background + consulta de status.
  * Listagem e remoção de documentos.
  * Consulta RAG com resposta via SSE + metadados de fontes.
* Adicionar política de limpeza (TTL) para workspaces inativos.

### Fase 3 — Frontend (React + TS + React Router)
* Estruturar rotas (`/` e `/consulta`) e camada de serviço (fetch + leitura de stream SSE).
* Implementar tela de upload com feedback de progresso por etapa.
* Implementar tela de consulta com renderização progressiva (Markdown + tabelas), citações expansíveis e histórico persistido no `localStorage`.
* Adicionar filtros no histórico e opção de fixar regras favoritas.

### Fase 4 — Teste em Sessão Real e Ajustes Finais
* Simular uma sessão de RPG consultando regras sob pressão de tempo.
* Ajustar prompt (equilíbrio entre concisão do *TL;DR* e completude dos detalhes), limites de upload e mensagens de erro.
* Revisar responsividade no celular.

---

## 7. Critérios de Aceite da V1 (Definition of Done)

* **Velocidade:** Primeiro token da resposta aparece na tela em menos de **2 segundos** após o envio da pergunta.
* **Confiabilidade:** 100% das respostas válidas citam o arquivo e o número da página; perguntas fora do material resultam em recusa clara (zero regra inventada).
* **Qualidade de leitura:** Tabelas e regras em PDFs de duas colunas são respondidas corretamente sem embaralhar valores.
* **Continuidade:** Fechar e reabrir o navegador mantém o histórico de pesquisas e os livros já indexados prontos para consulta imediata.
* **Pronto para V2:** A estrutura `workspace_id -> documents -> chunks` pode ser promovida para `table_id (Mesa)` com autenticação sem reescrever o pipeline de RAG.
