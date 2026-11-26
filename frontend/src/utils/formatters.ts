import type { ProcessingStage } from "@/types/api";

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${kb.toFixed(1)} KB`;
  const mb = kb / 1024;
  return `${mb.toFixed(1)} MB`;
}

export function formatRelativeTime(isoDate: string): string {
  const diffSeconds = Math.max(
    0,
    Math.floor((Date.now() - new Date(isoDate).getTime()) / 1000),
  );

  if (diffSeconds < 45) return "agora";
  const minutes = Math.floor(diffSeconds / 60);
  if (minutes < 60) return `há ${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `há ${hours} h`;
  const days = Math.floor(hours / 24);
  if (days === 1) return "ontem";
  return `há ${days} dias`;
}

export function formatElapsedDuration(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  if (safe < 60) return `${safe}s`;
  const minutes = Math.floor(safe / 60);
  const seconds = safe % 60;
  if (minutes < 60) {
    return seconds > 0 ? `${minutes}m ${seconds}s` : `${minutes}m`;
  }
  const hours = Math.floor(minutes / 60);
  const remMinutes = minutes % 60;
  return remMinutes > 0 ? `${hours}h ${remMinutes}m` : `${hours}h`;
}

interface StageMeta {
  label: string;
  progress: number;
}

export const PROCESSING_STAGE_META: Record<ProcessingStage, StageMeta> = {
  queued: { label: "Na fila para processamento...", progress: 10 },
  validating: { label: "Verificando texto selecionável...", progress: 25 },
  extracting: { label: "Extraindo páginas, colunas e tabelas...", progress: 50 },
  chunking: { label: "Organizando seções e regras...", progress: 75 },
  embedding: { label: "Indexando busca híbrida...", progress: 90 },
  completed: { label: "Pronto para consulta", progress: 100 },
  failed: { label: "Falha no processamento", progress: 100 },
};
