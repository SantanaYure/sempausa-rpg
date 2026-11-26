export const MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024; // 50 MB

export const ACCEPTED_EXTENSIONS = [
  ".pdf",
  ".docx",
  ".html",
  ".htm",
  ".md",
  ".txt",
] as const;

export const ACCEPTED_FILE_INPUT_ATTR = ACCEPTED_EXTENSIONS.join(",");

export interface FileValidationResult {
  valid: boolean;
  error?: string;
}

export function validateUploadFile(file: File): FileValidationResult {
  const lowerName = file.name.toLowerCase();
  const hasSupportedExt = ACCEPTED_EXTENSIONS.some((ext) =>
    lowerName.endsWith(ext),
  );

  if (!hasSupportedExt) {
    return {
      valid: false,
      error: `Formato não suportado para "${file.name}". Use PDF, DOCX, HTML, MD ou TXT.`,
    };
  }

  if (file.size <= 0) {
    return {
      valid: false,
      error: `O arquivo "${file.name}" está vazio.`,
    };
  }

  if (file.size > MAX_FILE_SIZE_BYTES) {
    return {
      valid: false,
      error: `"${file.name}" excede o limite de 50 MB.`,
    };
  }

  return { valid: true };
}
