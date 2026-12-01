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
  if (safe < 60) return `${safe} ${safe === 1 ? "segundo" : "segundos"}`;
  const minutes = Math.floor(safe / 60);
  const seconds = safe % 60;
  if (minutes < 60) {
    const minuteLabel = minutes === 1 ? "minuto" : "minutos";
    const secondLabel = seconds === 1 ? "segundo" : "segundos";
    return seconds > 0
      ? `${minutes} ${minuteLabel} e ${seconds} ${secondLabel}`
      : `${minutes} ${minuteLabel}`;
  }
  const hours = Math.floor(minutes / 60);
  const remMinutes = minutes % 60;
  const hourLabel = hours === 1 ? "hora" : "horas";
  const minuteLabel = remMinutes === 1 ? "minuto" : "minutos";
  return remMinutes > 0
    ? `${hours} ${hourLabel} e ${remMinutes} ${minuteLabel}`
    : `${hours} ${hourLabel}`;
}

interface StageMeta {
  label: string;
  progress: number;
}

export const PROCESSING_STAGE_META: Record<ProcessingStage, StageMeta> = {
  queued: { label: "Seu livro está aguardando para ser preparado...", progress: 10 },
  validating: { label: "Conferindo se o arquivo pode ser lido...", progress: 25 },
  extracting: { label: "Lendo o conteúdo, as páginas e as tabelas...", progress: 50 },
  chunking: { label: "Organizando o conteúdo do livro...", progress: 75 },
  embedding: { label: "Deixando seu livro pronto para consulta...", progress: 90 },
  completed: { label: "Pronto para consulta", progress: 100 },
  failed: { label: "Não foi possível preparar o livro", progress: 100 },
};

export function formatProcessingMessage(
  stage: ProcessingStage,
  detail?: string | null,
): string {
  const normalizedDetail = detail?.toLowerCase() ?? "";
  const isRateLimited =
    normalizedDetail.includes("limite temporário") ||
    normalizedDetail.includes("temporariamente ocupado");

  if (isRateLimited) {
    const waitSeconds = detail?.match(/aguardando\s+(\d+)\s*s/i)?.[1];
    return waitSeconds
      ? `O sistema está ocupado. Vamos tentar novamente em cerca de ${waitSeconds} segundos.`
      : "O sistema está ocupado. Vamos tentar novamente automaticamente.";
  }

  return PROCESSING_STAGE_META[stage].label;
}

export function formatDocumentError(errorCode: string | null): string {
  if (errorCode === "SCANNED_PDF") {
    return "Não foi possível ler o texto deste PDF. Envie um PDF pesquisável ou outro formato aceito.";
  }

  if (errorCode === "UNSUPPORTED_FILE_TYPE") {
    return "Este formato de arquivo não é aceito. Envie PDF, DOCX, HTML, MD ou TXT.";
  }

  if (errorCode === "EMPTY_PDF" || errorCode === "EMPTY_DOCUMENT") {
    return "Não foi possível ler o conteúdo deste arquivo. Confira o arquivo e tente novamente.";
  }

  return "Não foi possível preparar este livro para consulta.";
}
