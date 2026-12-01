import assert from "node:assert/strict";
import { describe, it, beforeEach } from "node:test";
import { parseRagSections } from "../src/utils/parseRagSections.ts";
import { validateUploadFile, MAX_FILE_SIZE_BYTES } from "../src/utils/fileValidation.ts";
import {
  formatDocumentError,
  formatElapsedDuration,
  formatFileSize,
  formatProcessingMessage,
} from "../src/utils/formatters.ts";
import {
  loadQueryHistory,
  saveQueryHistory,
} from "../src/storage/localStorage.ts";

describe("parseRagSections", () => {
  it("separa TL;DR, Detalhes e Fontes corretamente", () => {
    const md = [
      "### Resumo Direto (TL;DR)",
      "Faça um teste de manobra.",
      "",
      "### Detalhes / Exceções",
      "- Alvo fica desprevenido.",
      "",
      "### Fontes Citadas",
      "- **Livro.pdf** — Seção: *Combate* (Pág. 234)",
    ].join("\n");

    const parsed = parseRagSections(md);
    assert.equal(parsed.tldr, "Faça um teste de manobra.");
    assert.equal(parsed.details, "- Alvo fica desprevenido.");
    assert.match(parsed.sourcesMarkdown, /Livro\.pdf/);
    assert.equal(parsed.fallbackRaw, null);
  });

  it("usa fallbackRaw enquanto os cabeçalhos ainda não chegaram no stream", () => {
    const parsed = parseRagSections("Para agarrar um alvo...");
    assert.equal(parsed.tldr, "");
    assert.equal(parsed.fallbackRaw, "Para agarrar um alvo...");
  });
});

describe("validateUploadFile", () => {
  it("aceita extensões suportadas e rejeita inválidas ou acima de 50 MB", () => {
    const ok = validateUploadFile({ name: "Regras.PDF", size: 1024 } as File);
    assert.equal(ok.valid, true);

    const legacy = validateUploadFile({ name: "antigo.doc", size: 1024 } as File);
    assert.equal(legacy.valid, false);

    const empty = validateUploadFile({ name: "vazio.md", size: 0 } as File);
    assert.equal(empty.valid, false);

    const tooBig = validateUploadFile({
      name: "gigante.pdf",
      size: MAX_FILE_SIZE_BYTES + 1,
    } as File);
    assert.equal(tooBig.valid, false);
  });
});

describe("formatters", () => {
  it("formata tamanhos e durações", () => {
    assert.equal(formatFileSize(512), "512 B");
    assert.equal(formatFileSize(2048), "2.0 KB");
    assert.equal(formatFileSize(2 * 1024 * 1024), "2.0 MB");
    assert.equal(formatElapsedDuration(45), "45 segundos");
    assert.equal(formatElapsedDuration(125), "2 minutos e 5 segundos");
  });

  it("formata mensagens amigáveis de processamento e erro", () => {
    assert.match(
      formatProcessingMessage("embedding", "Limite temporário atingido. Aguardando 12s"),
      /12 segundos/,
    );
    assert.match(formatDocumentError("SCANNED_PDF"), /PDF pesquisável/i);
  });
});

describe("localStorage history retention", () => {
  const store = new Map<string, string>();

  beforeEach(() => {
    store.clear();
    Object.defineProperty(globalThis, "localStorage", {
      configurable: true,
      value: {
        getItem: (k: string) => store.get(k) ?? null,
        setItem: (k: string, v: string) => {
          store.set(k, v);
        },
        removeItem: (k: string) => {
          store.delete(k);
        },
      },
    });
  });

  it("preserva entradas fixadas e limita não fixadas a 100", () => {
    const entries = [
      {
        id: "pin-1",
        question: "Agarrar?",
        answer_markdown: "Regra",
        grounded: true,
        sources: [],
        pinned: true,
        created_at: new Date().toISOString(),
      },
      ...Array.from({ length: 110 }, (_, idx) => ({
        id: `recent-${idx}`,
        question: `Pergunta ${idx}`,
        answer_markdown: "Resposta",
        grounded: true,
        sources: [],
        pinned: false,
        created_at: new Date().toISOString(),
      })),
    ];

    const saved = saveQueryHistory(entries);
    assert.equal(saved.filter((e) => e.pinned).length, 1);
    assert.equal(saved.filter((e) => !e.pinned).length, 100);
    assert.equal(loadQueryHistory().length, 101);
  });
});
