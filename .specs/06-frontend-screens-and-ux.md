# 06 — Telas, Fluxos de UX, Componentes & Critérios de Aceite (V1)

Este documento especifica detalhadamente as telas, wireframes estruturais, interações, atalhos de teclado, responsividade e critérios de aceite do front-end do **sempausa-rpg (V1 MVP)**, seguindo a paleta **Lilás, Preto e Laranja** (`04-frontend-design-system.md`) e a arquitetura de serviços (`05-frontend-architecture.md`).

---

## 1. Shell Compartilhado (`AppLayout` & `AppHeader`)

Presente em todas as rotas (`/` e `/consulta`), com altura fixa compacta de **`56px`** (`sticky top-0 z-30`, fundo `#110E17/90` com `backdrop-blur-md` e borda inferior `#2B243D`):

```text
+-----------------------------------------------------------------------------------+
| [d20] sempausa-rpg             [Biblioteca]  [Mesa de Consulta]   [2 livros ✓]    |
+-----------------------------------------------------------------------------------+
```

* **Marca (esquerda):** Ícone minimalista de d20/livro em lilás (`#C084FC`) + logomarca `sempausa` (branco `#F7F4FC`) + `-rpg` (laranja `#F97316`), clicável para `/`.
* **Navegação central/direita (2 abas):**
  * `Biblioteca` (`/`) — aba ativa destacada com borda inferior/pill lilás (`#C084FC`).
  * `Consulta` (`/consulta`) — exibe badge numérico discreto com quantidade de livros `ready`.
* **Indicador de status da mesa (extrema direita):**
  * Quando há documentos processando: pill lilás animado (`Indexando 1...`).
  * Quando há livros prontos: pill discreto (`2 livros prontos`).
  * No mobile (`< 640px`): oculta textos secundários para manter o header em linha única limpa.

---

## 2. Rota `/` — Biblioteca da Sessão (`LibraryPage`)

Responsável por subir livros de regras / *homebrew*, acompanhar a indexação em tempo real e levar o mestre rapidamente para a consulta em mesa.

### 2.1. Wireframe Estrutural (Desktop)

```text
+-----------------------------------------------------------------------------------+
|  HEADER (56px)                                                                    |
+-----------------------------------------------------------------------------------+
|                                                                                   |
|  Biblioteca da Sessão                                    [ Ir para a Mesa  -> ]   |
|  Sem pausa em suas sessões. Suba seus livros e consulte regras em segundos.       |
|                                                                                   |
|  +-----------------------------------------------------------------------------+  |
|  |                        [ Ícone Upload Lilás ]                               |  |
|  |         Arraste seus livros de regras aqui ou clique para selecionar        |  |
|  |              PDF (texto), DOCX, HTML, MD ou TXT • Máx. 50 MB                |  |
|  |                        [ Selecionar Arquivos ]                              |  |
|  +-----------------------------------------------------------------------------+  |
|                                                                                   |
|  SEUS LIVROS NA MESA (3)                                                          |
|  +-----------------------------------------------------------------------------+  |
|  | [PDF] Tormenta20_JdA.pdf                          [● Pronto]       [Lixeira]|  |
|  |       18.4 MB • 416 páginas • 612 trechos indexados                         |  |
|  +-----------------------------------------------------------------------------+  |
|  | [MD]  regras_da_casa.md                           [↻ Processando]  [Lixeira]|  |
|  |       42 KB • Indexando busca híbrida... (90%)                              |  |
|  |       [========================================----] (barra lilás)          |  |
|  +-----------------------------------------------------------------------------+  |
|  | [PDF] suplemento_antigo_scan.pdf                  [▲ Erro]         [Lixeira]|  |
|  |       Este PDF parece ser escaneado (somente imagem) e não possui texto     |  |
|  |       selecionável. Envie um PDF pesquisável ou DOCX/MD/TXT.                |  |
|  +-----------------------------------------------------------------------------+  |
|                                                                                   |
+-----------------------------------------------------------------------------------+
```

### 2.2. Regras de Interação & Componentes da Biblioteca

1. **Cabeçalho + CTA Principal (`Ir para a Mesa ->`):**
   * Botão variante **`primary` (laranja `#F97316` com texto `#08070B`)**.
   * **Habilitado** assim que existir `>= 1` documento com `status === "ready"` (mesmo que outros ainda estejam processando).
   * **Desabilitado** quando não houver nenhum livro `ready`, exibindo dica textual discreta (*"Envie ao menos 1 livro pronto para iniciar"*).
   * No mobile, o botão ocupa largura total (`w-full`) logo abaixo do título ou fixo no rodapé se houver livros prontos, facilitando o toque com o polegar.

2. **Dropzone de Upload (`FileDropzone`):**
   * Suporta **drag-and-drop** e seleção via clique (`<input type="file" multiple accept=".pdf,.docx,.html,.htm,.md,.txt" />`).
   * Permite selecionar múltiplos arquivos de uma vez (dispara uploads sequenciais ou com concorrência máxima de 2 para não saturar a rede/backend).
   * Estado `dragover`: borda tracejada em lilás (`#C084FC`), fundo `#240D3B/60`, glow lilás e texto *"Solte para adicionar à mesa"*.
   * Validação client-side imediata antes do `POST`: extensão inválida ou tamanho > 50 MB exibe erro instantâneo via Toast.

3. **Card de Documento (`DocumentCard`):**
   * **Ícone por extensão:** badge compacto (`PDF`, `DOCX`, `HTML`, `MD`, `TXT`) estilizado na paleta escura/lilás.
   * **Estado `pending` / `processing`:** exibe badge lilás animado, rótulo amigável da etapa (`ProcessingStage` da spec `05`) e barra de progresso lilás (`#A855F7` → `#C084FC`).
   * **Estado `ready`:** badge verde esmeralda (`Pronto`), metadados (`tamanho • X páginas • Y trechos`). Se o arquivo foi destacado após tentativa de upload duplicado (`409`), aplica pulso breve de borda laranja (`1.5s`) para sinalizar onde ele já está.
   * **Estado `error`:** borda esquerda coral (`#F87171`), exibe `error_message` completa vinda do backend (com destaque claro para `SCANNED_PDF`) e botão rápido para remover da lista.
   * **Remoção segura (`ConfirmInline`):** clicar no ícone de lixeira troca o botão inline por `[ Confirmar ] [ Cancelar ]` por 5 segundos (sem usar `window.confirm` bloqueante). Ao confirmar, chama `DELETE /api/v1/documents/{id}` e atualiza a lista e o filtro de livros salvos.

4. **Estado Vazio (Nenhum documento ainda):**
   * Abaixo da dropzone, mostra 3 mini-cards horizontais (vertical no mobile) explicando o fluxo em 1 linha cada:
     1. **Suba o sistema:** PDFs de regras, suplementos e *homebrew* em Markdown/DOCX.
     2. **Indexação inteligente:** Preserva colunas e tabelas de dano, armas e magias.
     3. **Sem pausa na mesa:** Respostas diretas com TL;DR e página exata do livro.

---

## 3. Rota `/consulta` — Tela de Consulta em Mesa (`ConsultaPage`)

Tela de maior frequência de uso durante a sessão ao vivo. Projetada para **zero distração**, foco imediato na pergunta e leitura instantânea da resposta.

### 3.1. Wireframe Estrutural (Desktop — 2 Colunas)

```text
+-----------------------------------------------------------------------------------+
|  HEADER (56px)                                                                    |
+-------------------------+---------------------------------------------------------+
| HISTÓRICO DA MESA       |  +---------------------------------------------------+  |
| [ Buscar no histórico ] |  | Pergunte uma regra da mesa...     [/ ou Ctrl+K]   |  |
|                         |  |                                    [ Perguntar ->]|  |
| ★ FIXADAS (2)           |  +---------------------------------------------------+  |
| +---------------------+ |  Livros: [● Todos (2)] [Tormenta20_JdA] [regras_casa]  |
| | ★ Como funciona     | |                                                         |
| |   agarrar?          | |  =====================================================  |
| |   Pág. 234 • Pin    | |  ┃ ⚡ RESUMO DIRETO (TL;DR)             [Fixar] [Copiar]|
| +---------------------+ |  ┃ Para agarrar, faça uma manobra de combate (teste de  |
| | ★ Dano de queda     | |  ┃ ataque vs ataque do alvo). Se vencer, o alvo fica    |
| +---------------------+ |  ┃ agarrado e precisa vencer novo teste para escapar.   |
|                         |  =====================================================  |
| RECENTES (5)            |                                                         |
| +---------------------+ |  +---------------------------------------------------+  |
| | Condição despreve-  | |  | DETALHES / EXCEÇÕES                               |  |
| | nido reduz CA?      | |  | • Criatura agarrada fica desprevenida e imóvel    |  |
| | há 4 min            | |  |   [Tormenta20_JdA.pdf — Pág. 234].                |  |
| +---------------------+ |  | • Tabela Markdown renderizada com scroll-x...     |  |
| | Ação preparada      | |  +---------------------------------------------------+  |
| | há 12 min           | |                                                         |
| +---------------------+ |  FONTES CITADAS (2 trechos originais)                   |
|                         |  +---------------------------------------------------+  |
| [ Limpar não fixadas ]  |  | ▸ Tormenta20_JdA.pdf • Manobras        [Pág. 234] |  |
|                         |  +---------------------------------------------------+  |
|                         |  | ▾ Tormenta20_JdA.pdf • Condições       [Pág. 394] |  |
|                         |  |   │ "Agarrado: O personagem fica desprevenido e   |  |
|                         |  |   │  imóvel, sofre -2 em testes de ataque..."     |  |
|                         |  +---------------------------------------------------+  |
|                         |  TTFT: 640ms • Total: 1.38s • gemini-3.5-flash-lite     |
+-------------------------+---------------------------------------------------------+
```

### 3.2. Wireframe Estrutural (Mobile `< 1024px`)

```text
+-----------------------------------+
| [d20] sempausa-rpg  [Bib] [Hist]  |
+-----------------------------------+
| [ Pergunte uma regra...    ] [->] |
| [● Todos] [Livro Básico] [Casa]   |
+-----------------------------------+
| ┃ ⚡ RESUMO DIRETO (TL;DR)        |
| ┃ Resposta curta em destaque...   |
| [ ★ Fixar ] [ Copiar ]            |
+-----------------------------------+
| DETALHES / EXCEÇÕES               |
| • Lista e tabelas com overflow-x  |
+-----------------------------------+
| FONTES CITADAS (2)                |
| [▸ Livro • Seção       Pág. 234]  |
+-----------------------------------+
```
* No mobile, o botão **`[Hist]`** (ou ícone de relógio + contador de fixadas) abre o `HistoryPanel` como um **Drawer lateral deslizante** sobreposto com backdrop escuro (`bg-black/70`), fechável por `Esc`, clique fora ou botão `X`. Ao clicar em qualquer item do histórico, o drawer fecha automaticamente e exibe a resposta selecionada.

---

### 3.3. Componentes e Comportamentos da Tela de Consulta

#### A. Guard de Biblioteca Vazia
* Se o workspace tiver **0 documentos `ready`**:
  * Se houver documentos `pending`/`processing`: exibe card lilás animado com progresso resumido (*"Seus livros estão sendo indexados... A consulta será liberada automaticamente em instantes."*).
  * Se não houver nenhum documento: exibe `EmptyState` com botão **laranja** *"Ir para a Biblioteca e enviar livros"*.

#### B. Composer de Busca (`SearchComposer`)
* Input proeminente (textarea auto-expansível de 1 até 4 linhas, ou input dedicado) com foco automático ao abrir `/consulta` (em desktop).
* `Enter` envia a pergunta (mínimo 2 e máximo 1000 caracteres conforme `03-api-contracts.md`); `Shift + Enter` insere quebra de linha.
* Botão de ação à direita:
  * Normal: botão **laranja** (`Perguntar` / ícone `Send`).
  * Durante `connecting` ou `streaming`: troca para botão **`Parar`** (borda laranja/coral, ícone `Square`) que aciona `AbortController.abort()`.
* **Sugestões no estado inicial (`idle` sem resposta ativa):** exibe 3 chips clicáveis neutros (*"Como funciona agarrar?"*, *"Qual o dano de queda?"*, *"Como funciona ataque de oportunidade?"*) que preenchem e focam o campo (ou enviam direto).

#### C. Filtro de Livros (`BookFilterBar`)
* Renderizado apenas quando houver **`>= 2` documentos `ready`** (se houver só 1 livro, exibe apenas um indicador discreto do nome do livro ativo para economizar espaço vertical).
* Chip `Todos os livros` (ativo por padrão → envia `document_ids: null`) + 1 chip por documento `ready`.
* Chips selecionados recebem destaque **lilás** (`bg-lilac-950 border-lilac-400 text-lilac-200`).
* Persistido em `sempausa:v1:ui_prefs` (filtrando automaticamente IDs que eventualmente tenham sido deletados).

#### D. Área de Resposta em Streaming (`AnswerView`)
* Container com `aria-live="polite"` para acessibilidade sem spam de leitura.
* **Header da pergunta ativa:** exibe a pergunta feita (em destaque discreto) + badge se ela foi aberta do histórico local (*"Salvo no histórico • Sem uso de IA"*) ou gerada agora.
* **Estado `connecting` (antes do 1º token):** skeleton compacto com pulso lilás escuro + texto *"Buscando trechos nos seus livros..."*.
* **Estado `streaming` / `done`:**
  1. **Card TL;DR (Laranja):** aparece primeiro assim que os tokens começam a chegar, com cursor pulsante laranja no fim do texto ativo enquanto `streaming`.
  2. **Card Detalhes / Exceções:** renderizado com `react-markdown` + `remark-gfm` + `rehype-sanitize` e classes `.rpg-prose` (tabelas com scroll horizontal seguro no mobile).
  3. **Estado de Recusa (`grounded === false`):** substitui o destaque laranja do TL;DR por borda lilás/âmbar e badge *"Regra não encontrada nos arquivos"*, oferecendo botão rápido *"Revisar livros na Biblioteca"*.
  4. **Estado de Erro (`error`):** card com borda coral (`#F87171`), mensagem vinda de `SSEErrorPayload` ou erro de rede, e botão *"Tentar novamente"* que reenvia a mesma pergunta.
* **Barra de Ações da Resposta (visível em `done` ou ao visualizar item do histórico):**
  * **Fixar / Fixada (`Pin`):** alterna `pinned` no `localStorage`. Quando fixada, ícone e texto ficam em **laranja (`#FB923C`)**.
  * **Copiar:** copia a resposta Markdown formatada para a área de transferência (`navigator.clipboard.writeText`) e exibe feedback visual (*"Copiado!"* por 2s) — ideal para colar no chat do Discord, Roll20 ou Foundry VTT.
* **Acordeão de Fontes (`SourcesAccordion`):**
  * Lista todos os itens de `SourceCitation[]` recebidos no evento `sources`.
  * Cada item exibe: nome do arquivo, `section_title` em lilás claro, badge `Pág. X` em **laranja** e seta expansível.
  * Ao expandir, revela o `excerpt` literal do livro para conferência exata da regra pelo mestre.
* **Rodapé de Telemetria (sutil):** exibe `TTFT: 640ms • Total: 1.38s` em `JetBrains Mono` `11px` cor `--text-muted` (alinhado ao critério de < 2s TTFT do `plan_v1.md`).

#### E. Painel / Gaveta de Histórico (`HistoryPanel`)
* **Busca local instantânea:** input no topo que filtra em memória por `question` e `answer_markdown` (case/diacritic-insensitive) sem nenhuma chamada de rede.
* **Agrupamento:**
  1. **Fixadas (`pinned === true`):** sempre fixas no topo com ícone de alfinete **laranja**, ideal para regras consultadas toda sessão (*Agarrar*, *Queda*, *Ataque de Oportunidade*, *Cobertura*).
  2. **Recentes (`pinned === false`):** ordenadas da mais nova para a mais antiga, com timestamp relativo (*"agora"*, *"há 5 min"*, *"ontem"*).
* **Reabertura instantânea:** clicar em qualquer item carrega imediatamente pergunta, resposta Markdown, `grounded` e `sources` no `AnswerView`, **zero requisições HTTP e zero custo de IA**.
* **Ações por item (hover no desktop / visível no mobile):** botão rápido de fixar/desafixar e botão de excluir item individual.
* **Ação global no rodapé do painel:** *"Limpar não fixadas"* (com confirmação inline), preservando as regras favoritas da mesa.

---

## 4. Atalhos de Teclado & Acessibilidade (a11y)

### 4.1. Mapa de Atalhos (`hooks/useKeyboardShortcuts.ts`)
| Atalho | Contexto | Ação |
| :--- | :--- | :--- |
| `/` | Qualquer área fora de inputs na `/consulta` | Foca imediatamente o campo de pergunta |
| `Ctrl + K` / `Cmd + K` | Global na `/consulta` | Foca o campo de pergunta e seleciona o texto atual |
| `Esc` | Drawer aberto | Fecha o drawer de histórico |
| `Esc` | Streaming em andamento | Aborta a geração atual (`AbortController`) |
| `Esc` | Campo de pergunta focado (sem stream) | Remove foco do campo |
| `Alt + 1` / `Alt + 2` | Global | Alterna entre Biblioteca (`/`) e Consulta (`/consulta`) |

### 4.2. Requisitos de Acessibilidade e Mobile-First
* **Alvos de toque:** mínimo de `44px × 44px` em botões, chips de filtro e itens clicáveis no mobile.
* **Foco visível:** anel lilás (`--shadow-lilac-glow`) em todos os elementos interativos via `:focus-visible`.
* **Navegação por teclado:** Acordeão de fontes construído com `<button aria-expanded>` semântico; drawer mobile com trap de foco ou retorno de foco ao gatilho ao fechar.
* **Contraste garantido:** seguir rigorosamente a regra da Spec 04 (texto escuro `#08070B` sobre botões laranja `#F97316`).

---

## 5. Critérios de Aceite do Frontend (Definition of Done — V1)

Checklist verificável antes de encerrar a Fase 3 do `plan_v1.md`:

- [ ] **Identidade Visual:** Paleta Lilás, Preto Obsidiana e Laranja aplicada exclusivamente via tokens da Spec 04, em Dark Mode padrão e com contraste WCAG AA/AAA verificado.
- [ ] **Zero Login & Continuidade:** Recarregar a página ou fechar/reabrir o navegador mantém o `workspace_id`, a lista de livros indexados no backend e todo o histórico/fixados no `localStorage`.
- [ ] **Auto-Recovery de Workspace:** Simular um `404 WORKSPACE_NOT_FOUND` recria o workspace transparentemente sem quebrar a interface.
- [ ] **Upload & Feedback por Etapa:** Enviar PDF/DOCX/HTML/MD/TXT exibe progresso por etapa via polling de `1.5s`; enviar PDF escaneado exibe claramente o erro `SCANNED_PDF`; enviar arquivo duplicado (`409`) destaca o existente.
- [ ] **Streaming SSE Fluido:** Enviar pergunta exibe os primeiros tokens progressivamente assim que chegam da API, separando visualmente **Resumo Direto (TL;DR)**, **Detalhes / Exceções** (com tabelas Markdown responsivas) e **Fontes Citadas** expansíveis com trecho literal.
- [ ] **Cancelamento & Anti-Alucinação:** Botão *Parar* interrompe o stream imediatamente; respostas com `grounded: false` exibem estado visual claro de recusa.
- [ ] **Histórico Offline Instantâneo:** Pesquisar no histórico, fixar/desafixar regras e reabrir respostas antigas funciona instantaneamente sem disparar requisições à API.
- [ ] **Responsividade em Mesa:** Fluxo completo (upload → consulta → tabelas → acordeão de fontes → drawer de histórico) utilizável confortavelmente em viewport mobile (`375px`), tablet (`768px`) e desktop (`1280px+`) sem overflow horizontal indesejado.
