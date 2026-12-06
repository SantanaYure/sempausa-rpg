# SemPausa RPG

## A proposta

**Qual é o problema?** Durante uma sessão de RPG, procurar uma regra nos livros pode interromper o jogo e tomar tempo, especialmente quando não está claro em qual livro ou página ela aparece.

**Para quem?** Mestres e jogadores de RPG de mesa que precisam consultar rapidamente as regras dos livros usados pela própria mesa.

**Qual é a solução, em uma frase?** O SemPausa RPG permite perguntar sobre regras em linguagem natural e recebe uma resposta baseada nos livros da mesa, acompanhada de uma fonte clicável e da página correspondente.

**O que a primeira versão vai fazer?**

- Permitir que o mestre crie uma mesa e convide jogadores por um link.
- Receber livros em PDF, DOC ou DOCX e mostrar o andamento da preparação dos arquivos.
- Organizar os livros em uma biblioteca compartilhada pela mesa.
- Responder perguntas com base nos livros enviados e indicar arquivo e página; quando não houver evidência suficiente, informar que a regra não foi encontrada.
- Manter um histórico privado das consultas de cada participante.

**Como vou usar a IA?** Durante o desenvolvimento, vou usar IA para planejar etapas, esclarecer dúvidas, apoiar a geração e revisão de código, investigar erros e ajudar na criação e análise de testes. No produto, o Gemini vai elaborar respostas somente a partir dos trechos recuperados dos livros; o sistema valida as evidências e monta as citações para evitar páginas inventadas.

MVP de consulta rápida a regras de RPG de mesa, com fontes em página, biblioteca compartilhada por mesa e histórico individual.

## Estrutura

- `frontend/`: React, TypeScript, Vite, React Router e Supabase Auth.
- `backend/`: FastAPI, conversão de Word, ingestão, Gemini e busca RAG.
- `supabase/`: configuração local e migration com RLS, Storage privado, FTS e pgvector.
- `supabase/queries/pilot_metrics.sql`: consultas de p50/p95, avaliações e tempo de indexação para o piloto.
- `MVP_PLAN.md`: decisões, fluxo, critérios do piloto e limites conhecidos.

## Requisitos de execução

- Node.js 24+ e npm.
- Python 3.13+.
- Supabase local com Docker Desktop ativo, ou um projeto Supabase dedicado.
- LibreOffice Writer no backend para converter `.doc` e `.docx` em PDF.
- Chave do Gemini API. O app usa `gemini-3.5-flash-lite` e `gemini-embedding-001`.

## Configurar

1. Copie `frontend/.env.example` para `frontend/.env.local`.
2. Copie `backend/.env.example` para `backend/.env` e preencha as chaves. Nunca coloque a chave secreta do Supabase ou Gemini no frontend.
3. Para Supabase local, inicie o Docker Desktop e rode `supabase start`; aplique a migration local com `supabase migration up`. Consulte `supabase status` para as chaves locais.
4. Crie um ambiente Python em `backend/.venv`, instale `backend/requirements.txt` e inicie `uvicorn app.main:app --reload --port 8000` dentro de `backend/`.
5. Rode `npm ci` e `npm run dev` dentro de `frontend/`.

Depois das sessões, rode `supabase/queries/pilot_metrics.sql` no SQL Editor do projeto. As quotas excedidas aparecem nos logs do backend como `gemini_quota_exceeded`.

O workspace não contém chaves nem projeto remoto dedicado. Para a fase de piloto, confira as quotas efetivas no AI Studio. Os limites do Gemini gratuito variam por projeto/modelo e não são garantidos.

## Processamento e fontes

- PDFs precisam conter texto selecionável. PDFs escaneados recebem um erro informativo; OCR está fora do MVP.
- DOC/DOCX são convertidos em PDF uma vez, durante o upload. A referência aponta para a página do PDF interno, que pode divergir da numeração no Word local.
- Cada trecho preserva documento e página. O modelo só pode apontar IDs de evidência recuperados; o backend constrói os metadados da citação.
- Se não houver suporte nos materiais da mesa, a API responde que não encontrou a regra.
- No nível gratuito do Gemini, o Google pode usar perguntas e trechos enviados para melhorar produtos e permitir revisão humana. Cada membro deve aceitar o aviso antes da primeira consulta ou envio de arquivos.

## Meta do piloto

2 semanas, 5 mesas, cerca de 25 participantes, 3–5 sistemas/edições distribuídos entre as mesas e 25–40 consultas nos dias de sessão. Meta de p95 até 5 s para consultas a documentos prontos.
