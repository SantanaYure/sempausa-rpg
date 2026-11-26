# 05 — Arquitetura do Frontend, Estado, Serviços & Streaming SSE

Este documento especifica a arquitetura técnica do aplicativo web do **sempausa-rpg (V1 MVP)** em **React + TypeScript + React Router**, incluindo estrutura de pastas, integração com os contratos de `.specs/03-api-contracts.md`, gerenciamento de `workspace_id` sem login, polling de ingestão, cliente SSE incremental e persistência no `localStorage`.

---

## 1. Stack e Dependências (V1)

| Categoria | Tecnologia / Pacote | Papel |
| :--- | :--- | :--- |
| **Build / Dev Server** | `Vite 6+` | HMR rápido, bundle otimizado e proxy `/api` para o FastAPI |
| **Core UI** | `React 19` + `TypeScript 5` (`strict: true`) | SPA tipada e responsiva |
| **Roteamento** | `react-router` (v7, modo SPA) | Rotas `/` e `/consulta` + fallback |
| **Estilização** | `tailwindcss` (v4 via `@tailwindcss/vite`) | Tokens CSS da spec `04-frontend-design-system.md` |
| **Ícones** | `lucide-react` | Ícones vetoriais leves e consistentes |
| **Markdown & Tabelas** | `react-markdown` + `remark-gfm` + `rehype-sanitize` | Renderização segura (anti-XSS) de respostas RAG e tabelas GFM |
| **Testes (Recomendado)** | `vitest` + `@testing-library/react` | Testes unitários do parser SSE, parser de seções e storage |

> **Decisão de Estado (V1):** Evitar bibliotecas pesadas de estado global (Redux/MobX). Usar **React Context** enxuto (`WorkspaceProvider` + `ToastProvider`) combinado com hooks especializados (`useDocuments`, `useChatStream`, `useQueryHistory`), mantendo o bundle enxuto e o carregamento instantâneo em dispositivos móveis.

---

## 2. Estrutura de Diretórios (`frontend/`)

```text
frontend/
├── index.html                        # Carrega Google Fonts (Space Grotesk, Inter, JetBrains Mono) + title/meta dark
├── vite.config.ts                    # Plugin React, Tailwind v4 e proxy /api -> http://localhost:8000
├── tsconfig.json                     # strict: true, path alias "@/*" -> "./src/*"
├── .env.example                      # VITE_API_BASE_URL=/api/v1
└── src/
    ├── main.tsx                      # Entry point + RouterProvider
    ├── app/
    │   ├── router.tsx                # Rotas "/" (LibraryPage), "/consulta" (ConsultaPage) e fallback "*"
    │   ├── AppLayout.tsx             # Shell com AppHeader + ToastContainer + Outlet
    │   ├── WorkspaceContext.tsx      # Bootstrap e auto-recovery do workspace_id + lista de documentos
    │   └── ToastContext.tsx          # Notificações efêmeras (upload, duplicado, cópia, erros)
    ├── styles/
    │   ├── tokens.css                # Paleta Lilás/Preto/Laranja (@theme) — Spec 04
    │   ├── global.css                # Reset, scrollbar escura, focus-visible, prefers-reduced-motion
    │   └── markdown.css              # Regras .rpg-prose e tabelas responsivas
    ├── types/
    │   ├── api.ts                    # Espelho fiel das interfaces TS de 03-api-contracts.md
    │   └── frontend.ts               # Tipos internos de UI (StreamState, ParsedRagSections, UploadQueueItem)
    ├── storage/
    │   └── localStorage.ts           # Leitura/escrita segura com versionamento e proteção QuotaExceededError
    ├── services/
    │   ├── apiClient.ts              # Wrapper fetch com X-Workspace-ID, tratamento ApiError e detecção de 404 Workspace
    │   ├── workspaceService.ts       # POST /workspaces
    │   ├── documentService.ts        # upload, list, getStatus, delete + validação pré-upload
    │   └── chatStreamService.ts      # POST /chat/stream via ReadableStream + parser SSE incremental
    ├── utils/
    │   ├── parseRagSections.ts       # Separa TL;DR, Detalhes/Exceções e Fontes progressivamente durante o stream
    │   ├── formatters.ts             # Tamanho de arquivo (MB/KB), timestamps relativos, labels de ProcessingStage
    │   └── fileValidation.ts         # Validação client-side (.pdf/.docx/.html/.htm/.md/.txt, <= 50MB)
    ├── hooks/
    │   ├── useDocumentPolling.ts     # Polling de 1.5s para docs pending/processing com pausa em aba oculta
    │   ├── useChatStream.ts          # Máquina de estados do streaming + AbortController + gravação no histórico
    │   ├── useQueryHistory.ts        # CRUD do histórico local, busca instantânea, pin/unpin e limpeza
    │   └── useKeyboardShortcuts.ts   # "/", "Ctrl+K" / "Cmd+K", "Esc", "Alt+1", "Alt+2"
    ├── components/
    │   ├── ui/                       # Button, Badge, Card, EmptyState, ConfirmInline, Toast
    │   ├── layout/                   # AppHeader, MobileNavBadge
    │   ├── library/                  # FileDropzone, DocumentCard, DocumentList, StageProgressBar
    │   └── consulta/                 # SearchComposer, BookFilterBar, AnswerView, SourcesAccordion, HistoryPanel
    └── pages/
        ├── LibraryPage.tsx           # Rota "/" — Biblioteca da Sessão
        └── ConsultaPage.tsx          # Rota "/consulta" — Tela de Consulta em Mesa
```

---

## 3. Configuração de Ambiente e Proxy

### Variáveis de Ambiente (`frontend/.env.example`)
```env
# Prefixo da API REST/SSE. Em dev, usa o proxy do Vite para o FastAPI local.
VITE_API_BASE_URL=/api/v1
```

### Proxy no `vite.config.ts`
Em desenvolvimento local, o proxy evita problemas de CORS e **desabilita buffering** no SSE:
```typescript
server: {
  port: 5173,
  proxy: {
    "/api": {
      target: "http://localhost:8000",
      changeOrigin: true,
    },
  },
}
```

---

## 4. Ciclo de Vida do `workspace_id` Sem Login

Na V1 não existe autenticação. O isolamento da mesa depende de um `workspace_id` (UUID) enviado em `X-Workspace-ID`.

```mermaid
flowchart TD
    A["App monta (WorkspaceProvider)"] --> B{"Existe sempausa:v1:workspace no localStorage?"}
    B -- Não --> C["POST /api/v1/workspaces"]
    C --> D["Salva Workspace no localStorage"]
    D --> E["GET /api/v1/documents"]
    B -- Sim --> E
    E --> F{"Retornou 404 WORKSPACE_NOT_FOUND?"}
    F -- Não --> G["Carrega lista de documentos e inicia polling se necessário"]
    F -- Sim --> H["Auto-Recovery: POST /api/v1/workspaces"]
    H --> I["Atualiza localStorage, zera lista de docs e exibe Toast informativo"]
```

### Regras de Auto-Recovery
1. Workspaces inativos por mais de 30 dias são removidos pelo TTL do backend (`01-database-schema.md`).
2. Se **qualquer** chamada de documento ou chat retornar HTTP `404` com `error.code === "WORKSPACE_NOT_FOUND"`:
   * O `WorkspaceProvider` cria automaticamente um novo workspace via `POST /api/v1/workspaces`.
   * Atualiza o `localStorage` com o novo `workspace_id`.
   * Preserva o histórico local de consultas anteriores (pois ele é apenas leitura local no `localStorage`), mas exibe um toast de aviso (cor laranja): *"Sua sessão anterior expirou por inatividade. Uma nova mesa foi criada — reenvie seus livros para novas consultas."*
3. O bootstrap usa uma *promise singleton* em memória para evitar criação duplicada de workspaces no `React.StrictMode` em desenvolvimento.

---

## 5. Persistência no `localStorage`

### 5.1. Chaves Versionadas
Todas as chaves usam o prefixo `sempausa:v1:` para facilitar futuras migrações na V2:

| Chave | Estrutura | Propósito |
| :--- | :--- | :--- |
| `sempausa:v1:workspace` | `{ id: string, name: string, created_at: string }` | Identidade da sessão anônima |
| `sempausa:v1:history` | `QueryHistoryEntry[]` | Histórico de perguntas, respostas Markdown, fontes e flag `pinned` |
| `sempausa:v1:ui_prefs` | `{ selected_document_ids: string[] \| null, history_drawer_open_desktop: boolean }` | Preferências leves de filtros e layout |

### 5.2. Extensão Compatível de `QueryHistoryEntry`
Espelha `03-api-contracts.md` adicionando campos opcionais de telemetria e contexto de filtro:

```typescript
export interface QueryHistoryEntry {
  id: string;                      // crypto.randomUUID()
  question: string;
  answer_markdown: string;
  grounded: boolean;
  sources: SourceCitation[];
  pinned: boolean;
  created_at: string;              // ISO 8601
  document_ids?: string[] | null;  // Filtro ativo no momento da consulta
  ttft_ms?: number;                // Recebido do evento SSE "done"
  latency_ms?: number;             // Recebido do evento SSE "done"
}
```

### 5.3. Limites e Proteção contra `QuotaExceededError`
* **Limite de retenção:** máximo de **100 entradas não fixadas** (`pinned === false`). Entradas fixadas (`pinned === true`) nunca são removidas automaticamente.
* Ao atingir 100 entradas não fixadas, a mais antiga (`pinned === false`) é descartada (FIFO).
* Se `localStorage.setItem` lançar `QuotaExceededError`, o módulo `storage/localStorage.ts` remove progressivamente as 10 entradas não fixadas mais antigas (e, em último caso, trunca `excerpt` acima de 600 chars apenas dos itens mais antigos) antes de tentar salvar novamente, nunca travando a UI.
* Sempre envolver `JSON.parse` em `try/catch` com fallback seguro para array vazio em caso de dado corrompido.

---

## 6. Camada de Serviços & Upload / Polling

### 6.1. Validação Client-Side Pré-Upload (`utils/fileValidation.ts`)
Antes de enviar à API, validar localmente para feedback instantâneo:
* **Extensões aceitas:** `.pdf`, `.docx`, `.html`, `.htm`, `.md`, `.txt` (case-insensitive).
* **Tamanho máximo:** `50 * 1024 * 1024` bytes (`52_428_800` bytes).
* Em caso de violação, rejeitar localmente com mensagem amigável sem abrir requisição HTTP.

### 6.2. Mapeamento de Erros da API de Upload
| HTTP | `error.code` | Comportamento na UI |
| :--- | :--- | :--- |
| `400` | `UNSUPPORTED_FILE_TYPE` | Toast de erro + lista de formatos aceitos |
| `409` | `DUPLICATE_DOCUMENT` | Toast de aviso (laranja): *"Este arquivo já está na sua biblioteca."* e destaca o card existente usando `details.document_id` |
| `413` | `FILE_TOO_LARGE` | Toast de erro: *"Arquivo excede o limite de 50 MB."* |
| `404` | `WORKSPACE_NOT_FOUND` | Aciona auto-recovery do `WorkspaceProvider` |

### 6.3. Polling de Status (`hooks/useDocumentPolling.ts`)
* Ativo **somente** quando existir ao menos 1 documento na lista com `status === "pending" || status === "processing"`.
* Intervalo: **`1500ms`** conforme `03-api-contracts.md`.
* Executa `GET /api/v1/documents/{id}/status` em paralelo (`Promise.allSettled`) para os IDs pendentes/processando.
* **Otimização de bateria/rede:** escuta `document.visibilitychange` — pausa o timer quando a aba está oculta e dispara uma checagem imediata ao voltar ao foco.
* Ao transitar para `ready`, exibe toast discreto de confirmação (*"<arquivo> pronto para consulta!"*) e atualiza `page_count` e `chunk_count`.
* Ao transitar para `error` (ex.: `SCANNED_PDF`), interrompe o polling daquele ID e mantém o card em estado de erro com `error_message` visível.

### 6.4. Tabela de Progresso Visual por `ProcessingStage`
| `stage` | Rótulo na UI (pt-BR) | Progresso Estimado |
| :--- | :--- | :---: |
| `queued` | Na fila para processamento... | `10%` |
| `validating` | Verificando texto selecionável... | `25%` |
| `extracting` | Extraindo páginas, colunas e tabelas... | `50%` |
| `chunking` | Organizando seções e regras... | `75%` |
| `embedding` | Indexando busca híbrida... | `90%` |
| `completed` | Pronto para consulta | `100%` |
| `failed` | Falha no processamento | `100%` (cor erro) |

---

## 7. Cliente de Streaming SSE (`services/chatStreamService.ts`)

Como `EventSource` nativo do navegador não suporta método `POST`, corpo JSON nem o header customizado `X-Workspace-ID`, o cliente SSE **deve** ser implementado sobre `fetch()` + `ReadableStream`.

### 7.1. Requisitos Obrigatórios do Parser SSE
1. **Headers enviados:**
   * `Content-Type: application/json`
   * `Accept: text/event-stream`
   * `X-Workspace-ID: <uuid>`
2. **Cancelamento limpo:** Aceitar um `AbortSignal` para permitir o botão *"Parar geração"* e cancelar automaticamente um stream anterior se o usuário enviar outra pergunta imediatamente.
3. **Buffering incremental seguro:**
   * Usar `new TextDecoder("utf-8")` com `{ stream: true }` para não corromper caracteres acentuados UTF-8 (ex.: `ç`, `ã`, `é`) partidos entre dois chunks de rede.
   * Normalizar `\r\n` para `\n`.
   * Acumular texto em `buffer`, dividindo blocos completos pelo delimitador `\n\n` e preservando o restante incompleto no `buffer` até a próxima leitura.
4. **Dispatch tipado dos 4 eventos (`03-api-contracts.md`):**
   * `event: token` → `onToken(payload: SSETokenPayload)`
   * `event: sources` → `onSources(payload: SSESourcesPayload)`
   * `event: error` → `onError(payload: SSEErrorPayload)`
   * `event: done` → `onDone(payload: SSEDonePayload)`
5. **Tratamento de erro HTTP pré-stream:** Se `!response.ok`, ler o corpo JSON como `ApiErrorResponse` (sem tentar ler como SSE) e lançar `ApiError`.

### 7.2. Máquina de Estados da Consulta (`hooks/useChatStream.ts`)

```mermaid
stateDiagram-v2
    [*] --> idle
    idle --> connecting: submitQuestion()
    connecting --> streaming: Primeiro evento "token"
    connecting --> error: Erro HTTP / Rede / evento "error"
    connecting --> aborted: stop() ou nova pergunta
    streaming --> streaming: Eventos "token" / "sources"
    streaming --> done: Evento "done" (salva no histórico)
    streaming --> aborted: stop() (mantém texto parcial visível)
    streaming --> error: Evento "error" ou queda de rede
    done --> connecting: submitQuestion()
    done --> idle: Selecionar item do histórico / nova consulta
    aborted --> connecting: submitQuestion()
    error --> connecting: Tentar novamente / nova pergunta
```

* **Gravação no histórico:** ocorre automaticamente no evento `done` (ou se houver `token` + `sources` completos). Respostas abortadas antes de concluir ou com erro de rede **não** poluem o histórico salvo.

---

## 8. Parser Progressivo das Seções Markdown (`utils/parseRagSections.ts`)

O prompt de grounding (`02-rag-pipeline.md`) instrui o Gemini a responder sempre com os três cabeçalhos:
1. `### Resumo Direto (TL;DR)`
2. `### Detalhes / Exceções`
3. `### Fontes Citadas`

Para renderizar o card laranja de **TL;DR** separadamente do card de **Detalhes** mesmo **durante o streaming token a token**, o front-end usa um parser puro e tolerante:

```typescript
export interface ParsedRagSections {
  tldr: string;
  details: string;
  sourcesMarkdown: string;
  fallbackRaw: string | null; // Usado se o stream ainda não emitiu os cabeçalhos padrão
}
```

### Regras do Parser
1. Busca via regex case-insensitive os cabeçalhos `^###\s*Resumo Direto.*$`, `^###\s*Detalhes.*$` e `^###\s*Fontes Citadas.*$` (aceitando pequenas variações de acentuação/parênteses).
2. Enquanto apenas o início da resposta chegou (ex.: primeiros tokens antes de terminar o título), exibe o conteúdo no bloco inicial sem piscar ou sumir texto.
3. Assim que `### Detalhes / Exceções` começa a chegar, o card de detalhes aparece progressivamente abaixo do TL;DR.
4. O bloco `### Fontes Citadas` textual do Markdown pode ser omitido ou exibido de forma secundária quando o evento SSE `sources` já entregou os cards estruturados e expansíveis (`SourceCitation[]`), evitando redundância visual na tela. Se `sources[]` vier vazio, exibe o conteúdo textual de `sourcesMarkdown` normalmente.
5. **Segurança:** Todo conteúdo passado ao `react-markdown` passa por `rehype-sanitize` com schema padrão + suporte a elementos de tabela (`table`, `thead`, `tbody`, `tr`, `th`, `td`) garantindo proteção contra XSS mesmo em arquivos HTML/MD enviados pelo usuário.
