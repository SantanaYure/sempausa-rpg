# SemPausa RPG

> *Sem pausa em suas sessões.*

## A proposta

**Qual é o problema?** Durante uma sessão de RPG, procurar uma regra nos livros pode interromper o jogo e tomar tempo, especialmente quando não está claro em qual livro ou página ela aparece.

**Para quem?** Mestres e jogadores de RPG de mesa que precisam consultar rapidamente as regras dos livros usados pela própria mesa.

**Qual é a solução, em uma frase?** O SemPausa RPG permite perguntar sobre regras em linguagem natural e recebe uma resposta baseada nos livros da mesa, acompanhada de uma fonte clicável e da página correspondente.

**O que a primeira versão vai fazer?**

- Permitir criar e isolar automaticamente a sessão da mesa sem fricção de cadastro (com base pronta para mesas compartilhadas por link nas próximas versões).
- Receber livros em PDF, DOCX, HTML, MD ou TXT e mostrar o andamento da preparação dos arquivos em tempo real.
- Organizar os livros em uma biblioteca da sessão com filtro por livro na consulta.
- Responder perguntas via streaming (SSE) exclusivamente com base nos livros enviados, indicando arquivo, seção, página e trecho original expansível; quando não houver evidência suficiente, recusar explicitamente informando que a regra não foi encontrada.
- Manter um histórico local das consultas com busca instantânea e regras fixadas (*pin*) sem gastar novas chamadas de IA.

**Como vou usar a IA?** Durante o desenvolvimento, vou usar IA para planejar etapas, esclarecer dúvidas, apoiar a geração e revisão de código, investigar erros e ajudar na criação e análise de testes. No produto, o Gemini vai elaborar respostas somente a partir dos trechos recuperados dos livros; o sistema valida as evidências e monta as citações para evitar páginas inventadas.

---

## Estrutura do Projeto

- `frontend/`: SPA em React 19, TypeScript (`strict: true`), Vite, React Router v7 e Tailwind CSS v4 (Dark Mode — paleta Lilás, Preto e Laranja).
- `backend/`: API Python + FastAPI (REST + streaming SSE), pipeline de ingestão multi-coluna e tabelas (`PyMuPDF`, `pdfplumber`, `python-docx`, `BeautifulSoup`), busca híbrida com RRF (vetorial + lexical) e grounding estrito com Google Gemini API (e fallback opcional via Groq).
- `backend/sql/001_init.sql`: schema PostgreSQL 16+ com `pgvector` (`vector(768)`) e Full-Text Search (`tsvector`), contando também com fallback local automático em SQLite + BM25 para desenvolvimento sem Docker.
- `.specs/`: especificações técnicas completas de banco de dados, pipeline RAG, contratos de API/SSE, design system e arquitetura do frontend.
- `scripts/validate_rag.py`: CLI para validação de extração, chunking e precisão do RAG em livros reais.
- `tests/` e `frontend/tests/`: suítes de testes automatizados do backend e frontend.

> A versão inicial de prototipação (com Supabase) permanece preservada na branch [`v0-prototipo`](../../tree/v0-prototipo).

## Requisitos de Execução

- **Node.js** 22+ e `npm`
- **Python** 3.11+
- **PostgreSQL 16+ com `pgvector`** via Docker Compose *(opcional em dev: se o banco não estiver ativo, o backend usa automaticamente fallback local em SQLite)*
- Chave da **Google Gemini API** (`gemini-3.5-flash-lite` e `gemini-embedding-001` por padrão)

## Como Configurar e Executar

1. Copie `.env.example` para `.env` na raiz do projeto e preencha `GEMINI_API_KEY` (nunca versione chaves de API):
   ```bash
   cp .env.example .env
   ```
2. *(Opcional)* Suba o PostgreSQL + `pgvector` com Docker:
   ```bash
   docker compose up -d
   ```
3. Crie o ambiente virtual Python, instale as dependências e inicie a API FastAPI na porta `8001`:
   ```bash
   python -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   .venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8001
   ```
4. Instale as dependências do frontend e inicie o servidor Vite na porta `5173`:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
   *(No Windows, você também pode iniciar backend e frontend juntos executando `start_dev.bat`.)*

## Testes e Verificação

```bash
# Testes unitários do backend
.venv\Scripts\python.exe -m unittest discover -s tests -v

# Testes unitários, tipagem estrita e build do frontend
npm --prefix frontend test
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

## Processamento, Privacidade e Grounding

- **PDFs com texto selecionável:** PDFs apenas escaneados (imagem) são detectados antes da indexação e retornam aviso amigável (`SCANNED_PDF`); OCR pesado fica fora da V1.
- **Preservação de layout de RPG:** extração sensível a múltiplas colunas e conversão de tabelas de armas, magias e modificadores para Markdown estruturado.
- **Privacidade:** os arquivos brutos enviados são processados em arquivo temporário e descartados imediatamente após a indexação dos trechos; nunca ficam expostos para download.
- **Grounding estrito / zero alucinação:** toda resposta segue o formato **Resumo Direto (TL;DR)**, **Detalhes / Exceções** e **Fontes Citadas** com página e trecho literal. Quando a regra não consta nos livros da mesa, o sistema recusa explicitamente (`grounded: false`).
