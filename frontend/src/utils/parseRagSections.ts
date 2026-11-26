import type { ParsedRagSections } from "@/types/frontend";

const TLDR_HEADING = /^###\s*Resumo Direto[^\n]*$/im;
const DETAILS_HEADING = /^###\s*Detalhes[^\n]*$/im;
const SOURCES_HEADING = /^###\s*Fontes Citadas[^\n]*$/im;

export function parseRagSections(markdown: string): ParsedRagSections {
  const trimmed = markdown.trim();
  if (!trimmed) {
    return {
      tldr: "",
      details: "",
      sourcesMarkdown: "",
      fallbackRaw: null,
    };
  }

  const tldrMatch = TLDR_HEADING.exec(trimmed);
  const detailsMatch = DETAILS_HEADING.exec(trimmed);
  const sourcesMatch = SOURCES_HEADING.exec(trimmed);

  if (!tldrMatch && !detailsMatch && !sourcesMatch) {
    return {
      tldr: "",
      details: "",
      sourcesMarkdown: "",
      fallbackRaw: trimmed,
    };
  }

  const sliceSection = (
    startMatch: RegExpExecArray | null,
    nextMatches: Array<RegExpExecArray | null>,
  ): string => {
    if (!startMatch) return "";
    const contentStart = startMatch.index + startMatch[0].length;
    const nextIndexes = nextMatches
      .filter((m): m is RegExpExecArray => m !== null && m.index > contentStart)
      .map((m) => m.index);
    const contentEnd =
      nextIndexes.length > 0 ? Math.min(...nextIndexes) : trimmed.length;
    return trimmed.slice(contentStart, contentEnd).trim();
  };

  return {
    tldr: sliceSection(tldrMatch, [detailsMatch, sourcesMatch]),
    details: sliceSection(detailsMatch, [sourcesMatch]),
    sourcesMarkdown: sliceSection(sourcesMatch, []),
    fallbackRaw: null,
  };
}
