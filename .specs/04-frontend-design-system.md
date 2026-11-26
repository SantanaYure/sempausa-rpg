# 04 — Design System & Identidade Visual (Paleta Lilás, Preto e Laranja)

Este documento define o sistema visual, tokens de cor, tipografia, estilização de Markdown para regras de RPG e padrões de componentes do front-end do **sempausa-rpg (V1 MVP)**.

A direção visual foi projetada para **uso contínuo em sessões noturnas de RPG** (atrás do escudo do mestre, em notebooks, tablets ou celulares), combinando **Preto Obsidiana** como base de conforto visual, **Lilás Arcano** como identidade estrutural e interativa, e **Laranja Brasa** como cor de ação rápida e destaque de leitura imediata.

---

## 1. Direção Estética & Regra de Proporção

* **Modo padrão:** **Dark Mode nativo e exclusivo na V1** (evita ofuscar a mesa em ambientes com pouca luz).
* **Regra de distribuição cromática (70 / 20 / 10):**
  * **~70% Preto / Obsidiana:** Fundos, cards, painéis e superfícies de leitura longa.
  * **~20% Lilás:** Identidade da marca, hierarquia de títulos, estados de foco, seleção de filtros, progresso de indexação e elementos estruturais.
  * **~10% Laranja:** Pontos de atenção e velocidade em mesa — CTA principal (*"Ir para a Mesa"*), botão de envio de pergunta, destaque do card **Resumo Direto (TL;DR)**, regras fixadas (*pin*) e badges de número de página.

---

## 2. Tokens de Cor (Paleta Lilás, Preto e Laranja)

Todos os valores foram calibrados para manter contraste mínimo **WCAG AA (>= 4.5:1)** em texto corrido e **AAA (>= 7:1)** em áreas críticas de leitura e botões principais.

### 2.1. Escala Completa de Tokens

| Grupo | Token CSS | Hex / Valor | Uso Principal | Contraste / Nota |
| :--- | :--- | :--- | :--- | :--- |
| **Preto (Superfícies)** | `--bg-canvas` | `#08070B` | Fundo principal da aplicação (`body`) | Preto profundo com leve subtom lilás |
| | `--bg-surface-1` | `#110E17` | Cards, sidebar de histórico, header | Elevação nível 1 |
| | `--bg-surface-2` | `#191524` | Inputs, hover de linhas, cabeçalho de tabelas | Elevação nível 2 |
| | `--bg-surface-3` | `#241E33` | Popovers, chips neutros, botões secundários | Elevação nível 3 |
| | `--border-subtle` | `#2B243D` | Divisórias, bordas de cards e tabelas | Borda padrão discreta |
| | `--border-strong` | `#41355E` | Bordas em hover ou containers enfatizados | Borda de destaque |
| **Lilás (Primária)** | `--lilac-50` | `#FAF5FF` | Alto contraste em destaques lilás | — |
| | `--lilac-200` | `#E9D5FF` | Subtítulos e texto de apoio em cards lilás | ~13.9:1 sobre `#110E17` (AAA) |
| | `--lilac-300` | `#D8B4FE` | Links, ícones ativos, headings de regras (`h2/h3`) | ~10.6:1 sobre `#110E17` (AAA) |
| | `--lilac-400` | `#C084FC` | Primária interativa, anel de foco, borda ativa | ~7.2:1 sobre `#110E17` (AAA) |
| | `--lilac-500` | `#A855F7` | Barra de progresso, borda de dropzone ativa | — |
| | `--lilac-600` | `#9333EA` | Botão secundário sólido (`hover: #7E22CE`) | Texto `#FAF5FF` (~5.1:1 AA) |
| | `--lilac-950` | `#240D3B` | Fundo sutil para badges lilás e chips selecionados | Tint escuro |
| | `--lilac-glow` | `rgba(192, 132, 252, 0.18)` | Halo de foco e drag-over na dropzone | Sombra suave |
| **Laranja (Acento / CTA)** | `--orange-300` | `#FDBA74` | Texto/números em badges laranja escuros | ~11.4:1 sobre `#110E17` (AAA) |
| | `--orange-400` | `#FB923C` | Hover de CTA, ícone de regra fixada, cursor SSE | ~8.2:1 sobre `#110E17` (AAA) |
| | `--orange-500` | `#F97316` | CTA principal, botão enviar, borda do TL;DR | Usar texto `#08070B` (~7.2:1 AAA) |
| | `--orange-600` | `#EA580C` | Estado `active` / pressionado do CTA | — |
| | `--orange-950` | `#2C1206` | Fundo sutil do card TL;DR e badges de página | Tint aquecido escuro |
| | `--orange-glow` | `rgba(249, 115, 22, 0.22)` | Halo sutil em CTAs e foco da busca | Sombra suave |
| **Texto** | `--text-primary` | `#F7F4FC` | Texto principal de regras e perguntas | ~18.1:1 sobre `#110E17` (AAA) |
| | `--text-secondary` | `#B8AECB` | Descrições, subtítulos, metadados secundários | ~8.3:1 sobre `#110E17` (AAA) |
| | `--text-muted` | `#857A9B` | Placeholders, timestamps, telemetria TTFT | ~4.6:1 sobre `#110E17` (AA) |
| | `--text-on-accent` | `#08070B` | Texto sobre botões `--orange-500` e `--lilac-400` | Garante legibilidade AAA |
| **Semânticas** | `--status-ready` | `#34D399` | Badge `Pronto` (fundo `#0A241C`) | Apenas para confirmação de índice |
| | `--status-processing` | `#C084FC` | Badge `Processando` (fundo `#240D3B`) | Reutiliza Lilás da marca |
| | `--status-warning` | `#FB923C` | Aviso `409` duplicado / `grounded: false` (fundo `#2C1206`) | Reutiliza Laranja da marca |
| | `--status-error` | `#F87171` | Erro `SCANNED_PDF` / falha de API (fundo `#2A1215`) | Coral de alto contraste |

> **Regra obrigatória de contraste em botões Laranja:** Nunca usar texto branco (`#FFFFFF`) sobre `#F97316` ou `#FB923C` em texto normal (contraste < 3:1). Sempre usar `--text-on-accent` (`#08070B`) com peso `font-semibold` (`600`), atingindo contraste > 7:1 (AAA).

---

### 2.2. Implementação Base em CSS (`src/styles/tokens.css` — Tailwind CSS v4)

```css
@import "tailwindcss";

@theme {
  /* Superfícies (Preto / Obsidiana) */
  --color-canvas: #08070B;
  --color-surface-1: #110E17;
  --color-surface-2: #191524;
  --color-surface-3: #241E33;
  --color-border-subtle: #2B243D;
  --color-border-strong: #41355E;

  /* Primária (Lilás) */
  --color-lilac-50: #FAF5FF;
  --color-lilac-200: #E9D5FF;
  --color-lilac-300: #D8B4FE;
  --color-lilac-400: #C084FC;
  --color-lilac-500: #A855F7;
  --color-lilac-600: #9333EA;
  --color-lilac-700: #7E22CE;
  --color-lilac-950: #240D3B;

  /* Acento (Laranja) */
  --color-orange-300: #FDBA74;
  --color-orange-400: #FB923C;
  --color-orange-500: #F97316;
  --color-orange-600: #EA580C;
  --color-orange-950: #2C1206;

  /* Texto */
  --color-ink-primary: #F7F4FC;
  --color-ink-secondary: #B8AECB;
  --color-ink-muted: #857A9B;
  --color-ink-on-accent: #08070B;

  /* Semânticas */
  --color-ready: #34D399;
  --color-ready-bg: #0A241C;
  --color-error: #F87171;
  --color-error-bg: #2A1215;

  /* Tipografia */
  --font-display: "Space Grotesk", system-ui, -apple-system, sans-serif;
  --font-sans: "Inter", system-ui, -apple-system, sans-serif;
  --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, monospace;

  /* Raios */
  --radius-sm: 6px;
  --radius-md: 10px;
  --radius-lg: 14px;
  --radius-xl: 18px;

  /* Sombras e Glows */
  --shadow-card: 0 8px 24px -8px rgba(0, 0, 0, 0.65);
  --shadow-lilac-glow: 0 0 0 3px rgba(192, 132, 252, 0.25);
  --shadow-orange-glow: 0 0 20px -4px rgba(249, 115, 22, 0.35);
}
```

---

## 3. Tipografia & Hierarquia de Leitura em Mesa

A tipografia prioriza **escaneabilidade instantânea** sob pressão de tempo durante o combate ou interpretação.

| Papel | Família | Peso | Tamanho / Line-height | Uso |
| :--- | :--- | :---: | :--- | :--- |
| **Marca / Títulos de Tela** | `Space Grotesk` | `700` | `1.5rem–1.875rem` / `1.2` | Header, título da Biblioteca, estados vazios |
| **Cabeçalhos de Seção** | `Space Grotesk` | `600` | `1.05rem–1.15rem` / `1.3` | Títulos das seções de resposta e painéis |
| **Resumo Direto (TL;DR)** | `Inter` | `500` | `1.05rem` (`16.8px`) / `1.55` | Leitura em 2 segundos no topo da resposta |
| **Corpo de Regras / Listas** | `Inter` | `400` | `0.9375rem` (`15px`) / `1.6` | Detalhes, exceções, descrições |
| **Tabelas de RPG** | `Inter` + `tabular-nums` | `400/600` | `0.875rem` (`14px`) / `1.45` | Tabelas de dano, armas, magias, modificadores |
| **Dados, Siglas & Metadados** | `JetBrains Mono` | `500` | `0.8125rem` (`13px`) / `1.4` | `1d20+5`, `CA`, `CD`, `Pág. 234`, `TTFT 680ms`, atalhos `Ctrl+K` |

* Carregar `Space Grotesk` (600, 700), `Inter` (400, 500, 600) e `JetBrains Mono` (400, 500) via Google Fonts com `display=swap`.

---

## 4. Estilização Específica de Respostas RAG (`.rpg-prose`)

Como o backend impõe três seções fixas via System Prompt (`02-rag-pipeline.md`), o front-end aplica tratamento visual distinto a cada bloco para máxima velocidade de leitura:

### 4.1. Bloco `Resumo Direto (TL;DR)`
* **Container:** fundo gradiente sutil `linear-gradient(135deg, rgba(249, 115, 22, 0.10), rgba(17, 14, 23, 0.95))`, borda `1px solid rgba(249, 115, 22, 0.32)`, barra lateral esquerda de `4px solid var(--color-orange-500)`, raio `14px`, padding `16px 20px`.
* **Etiqueta superior:** ícone de raio (`Zap`) + texto `RESUMO DIRETO (TL;DR)` em `JetBrains Mono` `11px` uppercase `tracking-wider` na cor `--color-orange-300`.
* **Quando `grounded === false` (recusa):** troca a barra lateral para `--color-lilac-400` e o rótulo para `NÃO ENCONTRADO NOS LIVROS`, deixando claro visualmente que o sistema não inventou a regra.

### 4.2. Bloco `Detalhes / Exceções`
* **Container:** fundo `--color-surface-1`, borda `1px solid var(--color-border-subtle)`, raio `14px`, padding `20px`.
* **Negrito (`<strong>`):** cor `--color-lilac-200` com peso `600` (destaca termos-chave de regras sem poluir).
* **Código inline (`<code>`, fórmulas de dados como `2d6+3`):** fundo `--color-lilac-950`, texto `--color-orange-300`, borda `1px solid rgba(192, 132, 252, 0.25)`, fonte `JetBrains Mono`, padding `1px 6px`, raio `5px`.
* **Listas (`<ul>/<ol>`):** marcadores na cor `--color-lilac-400`, espaçamento vertical `0.45rem`.
* **Tabelas Markdown (GFM):**
  * Wrapper obrigatório com `overflow-x: auto` e borda arredondada (`1px solid var(--color-border-subtle)`) para nunca quebrar o layout no mobile.
  * `<thead>`: fundo `--color-surface-2`, texto `--color-lilac-300`, `font-semibold`, `text-xs uppercase tracking-wide`.
  * `<tbody> tr`: linhas alternadas (`even:bg-surface-2/40`), `hover:bg-lilac-950/35`, `font-variant-numeric: tabular-nums`.
  * `td/th`: padding `10px 14px`, borda inferior `1px solid var(--color-border-subtle)`.

### 4.3. Citações & Cards de Fontes (`Sources`)
* Referências inline no formato `[Nome do Arquivo — Pág. X]` podem ser estilizadas com badge sutil ou realce tipográfico.
* Os cards expansíveis vindos do evento SSE `sources` usam:
  * Fundo `--color-surface-1`, borda `--color-border-subtle`, hover com borda `--color-lilac-400/60`.
  * **Pill de página (`Pág. 234`):** fundo `--color-orange-950`, texto `--color-orange-300`, borda `1px solid rgba(249, 115, 22, 0.35)`, fonte `JetBrains Mono`.
  * **Trecho literal (`excerpt`) expandido:** bloco `blockquote` com fundo `--color-canvas`, borda esquerda `2px solid var(--color-lilac-500)`, fonte `Inter` `13.5px`, preservando quebras de linha.

---

## 5. Catálogo de Componentes Base (Variantes)

### 5.1. Botões
| Variante | Fundo | Texto | Borda | Hover / Active | Uso |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`primary` (CTA Laranja)** | `--color-orange-500` | `--color-ink-on-accent` (`#08070B`) | `none` | Hover `--color-orange-400` + `--shadow-orange-glow`; Active `--color-orange-600` | *"Ir para a Mesa"*, Enviar pergunta |
| **`secondary` (Lilás)** | `--color-lilac-950` | `--color-lilac-200` | `1px solid var(--color-lilac-500)/40` | Hover `--color-lilac-600` + texto `#FAF5FF` | Selecionar arquivo, ações secundárias importantes |
| **`ghost`** | `transparent` | `--color-ink-secondary` | `1px solid transparent` | Hover `--color-surface-2` + texto `--color-ink-primary` | Copiar, fechar drawer, limpar filtro |
| **`danger-ghost`** | `transparent` | `--color-error` | `1px solid transparent` | Hover `--color-error-bg` + borda `--color-error`/40 | Remover livro, limpar histórico |

### 5.2. Inputs e Busca
* **Fundo:** `--color-surface-2` (ou `--color-surface-1` no composer principal).
* **Borda padrão:** `1px solid var(--color-border-subtle)`.
* **Estado `:focus-visible`:** borda `--color-lilac-400` + `box-shadow: var(--shadow-lilac-glow)` (nunca remover outline sem substituto visível).
* **Badge de atalho (`/` ou `Ctrl+K`):** fundo `--color-surface-3`, borda `--color-border-strong`, texto `--color-ink-muted` em `JetBrains Mono` `11px`.

### 5.3. Badges de Status de Documento
| Status | Fundo | Texto | Borda | Ícone / Animação |
| :--- | :--- | :--- | :--- | :--- |
| `pending` / `processing` | `--color-lilac-950` | `--color-lilac-300` | `--color-lilac-500/40` | `Loader2` girando (`animate-spin`) |
| `ready` | `--color-ready-bg` | `--color-ready` | `--color-ready/35` | `CheckCircle2` |
| `error` | `--color-error-bg` | `--color-error` | `--color-error/40` | `AlertTriangle` |

### 5.4. Motion & Feedback Visual
* **Cursor de streaming SSE:** bloco retangular fino (`2px × 1.1em`) na cor `--color-orange-400` com pulso suave ao final do último token enquanto `status === 'streaming'`.
* **Dropzone em `dragover`:** borda tracejada muda de `--color-border-strong` para `--color-lilac-400`, fundo recebe `--color-lilac-950/60` e leve escala `scale-[1.005]`.
* **Transições:** rápidas (`150ms ease-out`) para sensação de resposta imediata em mesa.
* **Acessibilidade de movimento:** envolver animações não essenciais em `@media (prefers-reduced-motion: reduce)` desabilitando pulsos e transições amplas.
