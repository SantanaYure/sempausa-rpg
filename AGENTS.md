# AGENTS.md — sempausa-rpg

> **Slogan:** *Sem pausa em suas sessões.*  
> Assistente de consulta rápida de regras para RPG de mesa com RAG híbrido, grounding estrito e streaming em tempo real.

---

## 1. Fonte de Verdade (Specs Obrigatórias)

Antes de implementar ou alterar qualquer módulo, consulte a spec correspondente:

| Documento | Escopo |
| :--- | :--- |
| `plan_v1.md` | Visão geral do MVP V1, escopo IN/OUT e fases de execução |
| `.specs/01-database-schema.md` | PostgreSQL + `pgvector` + FTS (`workspaces`, `documents`, `chunks`) e query RRF |
| `.specs/02-rag-pipeline.md` | Ingestão multi-coluna, tabelas, detecção de PDF escaneado, chunking e System Prompt |
| `.specs/03-api-contracts.md` | Endpoints `/api/v1/*`, header `X-Workspace-ID`, schemas Pydantic/TS e protocolo SSE |
| `.specs/04-frontend-design-system.md` | Design System Dark Mode — **Paleta Lilás, Preto e Laranja**, tipografia e `.rpg-prose` |
| `.specs/05-frontend-architecture.md` | Arquitetura do SPA, `workspace_id`, `localStorage`, polling e cliente SSE (`ReadableStream`) |
| `.specs/06-frontend-screens-and-ux.md` | Wireframes e UX das rotas `/` (Biblioteca) e `/consulta` (Mesa), atalhos e DoD |

---

## 2. Stack Tecnológica

### Frontend (`frontend/`)
* **Tecnologias obrigatórias:** **React**, **TypeScript** (`strict: true`), **react-router** e **Tailwind CSS** (v4 via `@tailwindcss/vite`).
* **Build:** Vite.
* **Apoio (V1):** `lucide-react` (ícones), `react-markdown` + `remark-gfm` + `rehype-sanitize` (renderização segura de Markdown e tabelas de RPG).
* **Estado:** React Context + custom hooks + `localStorage` (sem Redux/Zustand na V1).

### Backend (Python)
* **API:** Python + FastAPI (REST + SSE).
* **Banco & Busca:** PostgreSQL 16+ com `pgvector` (`vector(768)`) e Full-Text Search (RRF híbrido).
* **Parsing:** PyMuPDF (`fitz`), `pdfplumber`, `python-docx`, `BeautifulSoup`.
* **IA:** Google Gemini API (`GEMINI_MODEL` e `EMBEDDING_MODEL` configuráveis via `.env`).

---

## 3. Regras Inegociáveis da V1

1. **Sem login na V1:** isolamento de sessão feito via `workspace_id` (UUID) salvo em `localStorage` (`sempausa:v1:workspace`) e enviado no header `X-Workspace-ID`. Tratar `404 WORKSPACE_NOT_FOUND` com auto-recovery automático.
2. **Grounding estrito / zero alucinação:** respostas devem usar **exclusivamente** os trechos recuperados dos documentos enviados. Se a regra não constar no material, recusar explicitamente (`grounded: false`).
3. **Formato fixo de resposta RAG:** `### Resumo Direto (TL;DR)`, `### Detalhes / Exceções` e `### Fontes Citadas`, entregue via SSE (`token`, `sources`, `error`, `done`).
4. **Identidade Visual (Lilás, Preto e Laranja):**
   * Dark Mode nativo (`#08070B` / `#110E17` / `#191524`), Lilás (`#C084FC` / `#A855F7`) como primária e Laranja (`#F97316` / `#FB923C`) para CTAs, TL;DR, fixados e badges de página.
   * **Contraste obrigatório:** botões laranja (`#F97316` / `#FB923C`) devem usar texto escuro `#08070B` (`--color-ink-on-accent`), nunca texto branco.
   * Use sempre os tokens definidos em `frontend/src/styles/tokens.css` (Spec 04).
5. **Privacidade:** arquivos brutos enviados não são expostos para download após a indexação.
6. **Idioma da UI e prompts:** Português do Brasil (`pt-BR`). Código, tipos e nomes de arquivos em inglês (rotas de usuário em português conforme Spec 06: `/` e `/consulta`).

---

## 4. Comandos Úteis

### Frontend (`frontend/`)
```bash
cd frontend
npm install          # Instala dependências
npm run dev          # Servidor Vite em http://localhost:5173 (proxy /api -> :8001)
npm run typecheck    # Checagem estrita TypeScript (tsc --noEmit)
npm run build        # Build de produção (tsc -b && vite build)
```

### Backend (`backend/` — Python + FastAPI)
```bash
# Opcional: subir PostgreSQL + pgvector na porta 5432 (sem Postgres, usa fallback SQLite local em dev)
docker compose up -d

# Subir API FastAPI na porta 8001 (proxy do Vite aponta para :8001)
.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8001
```

### Validação de RAG (Python)
```bash
# Ambiente virtual Python em .venv/
.venv\Scripts\python.exe scripts/validate_rag.py --help
```

---

## 5. Convenções de Código

* **TypeScript:** `strict: true`, sem `any` implícito ou explícito; manter `frontend/src/types/api.ts` sincronizado com `.specs/03-api-contracts.md`.
* **SSE:** sempre usar `fetch()` + `ReadableStream` + `TextDecoder({ stream: true })` + `AbortController` (nunca `EventSource`, pois o endpoint é `POST` com header `X-Workspace-ID`).
* **Markdown:** sanitizar toda saída renderizada com `rehype-sanitize` mantendo suporte a tabelas GFM com scroll horizontal no mobile.
* **Segredos:** nunca commitar `.env` ou chaves de API.
