import type { QueryHistoryEntry } from "@/types/api";
import type { StoredWorkspace, UiPreferences } from "@/types/frontend";

const STORAGE_KEYS = {
  WORKSPACE: "sempausa:v1:workspace",
  HISTORY: "sempausa:v1:history",
  UI_PREFS: "sempausa:v1:ui_prefs",
} as const;

const MAX_UNPINNED_HISTORY = 100;

function safeParseJson<T>(raw: string | null, fallback: T): T {
  if (!raw) return fallback;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

export function loadWorkspace(): StoredWorkspace | null {
  return safeParseJson<StoredWorkspace | null>(
    localStorage.getItem(STORAGE_KEYS.WORKSPACE),
    null,
  );
}

export function saveWorkspace(workspace: StoredWorkspace): void {
  localStorage.setItem(STORAGE_KEYS.WORKSPACE, JSON.stringify(workspace));
}

export function clearWorkspace(): void {
  localStorage.removeItem(STORAGE_KEYS.WORKSPACE);
}

export function loadUiPreferences(): UiPreferences {
  return safeParseJson<UiPreferences>(
    localStorage.getItem(STORAGE_KEYS.UI_PREFS),
    {
      selected_document_ids: null,
      history_drawer_open_desktop: true,
    },
  );
}

export function saveUiPreferences(prefs: UiPreferences): void {
  try {
    localStorage.setItem(STORAGE_KEYS.UI_PREFS, JSON.stringify(prefs));
  } catch {
    // Preferências de UI são opcionais; falha silenciosa evita interromper a mesa.
  }
}

export function loadQueryHistory(): QueryHistoryEntry[] {
  const parsed = safeParseJson<unknown>(
    localStorage.getItem(STORAGE_KEYS.HISTORY),
    [],
  );
  return Array.isArray(parsed) ? (parsed as QueryHistoryEntry[]) : [];
}

function pruneUnpinned(
  entries: QueryHistoryEntry[],
  maxUnpinned: number,
): QueryHistoryEntry[] {
  let unpinnedCount = 0;
  return entries.filter((entry) => {
    if (entry.pinned) return true;
    unpinnedCount += 1;
    return unpinnedCount <= maxUnpinned;
  });
}

export function saveQueryHistory(entries: QueryHistoryEntry[]): QueryHistoryEntry[] {
  let candidate = pruneUnpinned(entries, MAX_UNPINNED_HISTORY);

  for (let attempt = 0; attempt < 5; attempt += 1) {
    try {
      localStorage.setItem(STORAGE_KEYS.HISTORY, JSON.stringify(candidate));
      return candidate;
    } catch (error) {
      const isQuotaError =
        error instanceof DOMException &&
        (error.name === "QuotaExceededError" || error.code === 22);
      if (!isQuotaError) {
        return candidate;
      }

      const unpinnedTotal = candidate.filter((item) => !item.pinned).length;
      if (unpinnedTotal > 0) {
        candidate = pruneUnpinned(candidate, Math.max(0, unpinnedTotal - 10));
      } else {
        candidate = candidate.map((item) => ({
          ...item,
          sources: item.sources.map((src) => ({
            ...src,
            excerpt: src.excerpt.slice(0, 600),
          })),
        }));
      }
    }
  }

  return candidate;
}
