# Plano do MVP — SemPausa RPG

## Objetivo

Permitir que uma mesa consulte regras dos próprios livros sem interromper a sessão: pergunta em linguagem natural, resposta curta e fonte clicável com arquivo e página. Sem evidência suficiente, o produto deve dizer que não encontrou a resposta nos materiais da mesa.

## Recorte acordado

- Piloto de 2 semanas, com 5 mesas, cerca de 25 participantes e 25–40 consultas nos dias de sessão.
- Cada mesa tem um sistema e uma edição; pode reunir vários livros dessa edição.
- O mestre envia e administra livros. Jogadores entram por link revogável, com login, e podem consultar.
- A biblioteca é compartilhada pela mesa; o histórico de consultas é privado por membro.
- Cada livro tem identificação sugerida pelo sistema e confirmação/correção do mestre.
- Aceitar PDF com texto extraível, DOC e DOCX. Detectar PDF escaneado e informar que ainda não há OCR.
- Converter DOC/DOCX em PDF durante a ingestão. Citações de Word apontam para a página da renderização interna.
- A consulta a documentos já indexados tem meta de p95 até 5 segundos, medida no piloto.
- Usar Gemini no nível gratuito, com aviso e aceite explícito antes da primeira consulta ou envio de arquivo de cada usuário. O aviso informa que perguntas e trechos dos livros enviados podem ser usados para melhorar produtos e passar por revisão humana.

## Fluxo principal

1. Mestre cria uma mesa e envia o primeiro livro.
2. Backend guarda o original, extrai texto por página e sugere sistema/edição.
3. Mestre confirma/corrige; a mesa fica vinculada àquela edição.
4. Backend divide páginas em trechos, gera embeddings e marca o livro como pronto.
5. Jogadores convidados perguntam; busca híbrida combina termos exatos e similaridade vetorial dentro da mesa.
6. Gemini responde somente com base nos trechos recuperados. O backend valida os IDs de evidência e monta as citações com os metadados reais.
7. A consulta e a resposta vão para o histórico privado do membro.

## Arquitetura

- Frontend: React, TypeScript, Vite e React Router; interface em português.
- Identidade e dados: Supabase Auth, PostgreSQL, Storage privado e RLS por mesa/membro.
- Backend: FastAPI para autorização das operações privilegiadas, upload, conversão, ingestão e RAG. Chave secreta do Supabase e chave Gemini só no servidor.
- Documentos: PyMuPDF extrai e preserva a página. LibreOffice converte DOC/DOCX em PDF. `python-docx` valida e lê metadados DOCX; não define a paginação final.
- Recuperação: Gemini Embedding 001 com saída de 1.536 dimensões, normalizada; pgvector com HNSW, mais FTS do Postgres e fusão de rankings.
- Geração: Gemini 3.5 Flash-Lite. O backend gera citações a partir dos trechos recuperados, sem aceitar páginas inventadas pelo modelo.
- Ingestão: assíncrona para que conversão e indexação ocorram fora do caminho de consulta. O estado do arquivo aparece na interface.

## Critérios do piloto

- Consultas em arquivos prontos: p95 até 5 s.
- Toda afirmação respondida deve apontar para trechos recuperados; sem suporte, a resposta deve ser “Não encontrei nos materiais desta mesa”.
- Links de citação devem abrir o arquivo e a página citada.
- Histórico de um membro não pode ser lido por outro membro da mesma mesa.
- Medir latência, erros/quota 429, tempo de ingestão, taxa de respostas consideradas úteis e falhas de citação.
- O histórico guarda latência, avaliações e falhas de validação de citação; cada arquivo guarda tempos de extração e indexação. O relatório está em `supabase/queries/pilot_metrics.sql`, e estouros de quota aparecem nos logs do backend.
- Antes de iniciar as cinco mesas, conferir no AI Studio as quotas efetivas do projeto gratuito; a documentação diz que os limites variam e não são garantidos.

## Suposições de implementação

- Autenticação por e-mail e senha, sem login social no primeiro recorte.
- Interface e respostas em português do Brasil; aceitar livros em português ou inglês no piloto.
- Link de convite expira em 7 dias e o mestre pode revogá-lo. Jogador precisa entrar antes de aceitá-lo.
- Limite inicial de upload: 50 MiB por arquivo, ajustável por configuração.
- A ingestão usa tarefas em segundo plano do FastAPI; se o processo cair durante a tarefa, o mestre poderá reenviar o arquivo. Uma fila durável pode entrar após o piloto.
- Não há projeto Supabase dedicado nem chaves Gemini/Supabase fornecidas neste workspace. A integração fica configurável por `.env`; nenhuma instância existente será alterada.

## Riscos que o piloto deve medir

- Limites gratuitos podem bloquear ingestão ou consulta; a aplicação deve exibir estado temporário e não responder com conhecimento externo.
- Layout DOC/DOCX pode variar entre instalações; a citação usa a renderização armazenada pelo produto.
- PDF com páginas escaneadas não será indexado; a interface mostrará erro específico.
- Um p95 de 5 s é uma meta, não uma garantia do provedor gratuito.
