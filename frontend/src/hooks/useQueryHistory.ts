import { useCallback, useMemo, useState } from "react";
import { loadQueryHistory, saveQueryHistory } from "@/storage/localStorage";
import type { QueryHistoryEntry } from "@/types/api";

function normalizeSearch(value: string): string {
  return value
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase();
}

export function useQueryHistory() {
  const [entries, setEntries] = useState<QueryHistoryEntry[]>(() =>
    loadQueryHistory(),
  );
  const [searchQuery, setSearchQuery] = useState("");

  const addEntry = useCallback(
    (entry: Omit<QueryHistoryEntry, "id" | "pinned" | "created_at">) => {
      const created: QueryHistoryEntry = {
        ...entry,
        id: crypto.randomUUID(),
        pinned: false,
        created_at: new Date().toISOString(),
      };
      setEntries((prev) => saveQueryHistory([created, ...prev]));
      return created;
    },
    [],
  );

  const togglePin = useCallback((id: string) => {
    setEntries((prev) =>
      saveQueryHistory(
        prev.map((item) =>
          item.id === id ? { ...item, pinned: !item.pinned } : item,
        ),
      ),
    );
  }, []);

  const deleteEntry = useCallback((id: string) => {
    setEntries((prev) => saveQueryHistory(prev.filter((item) => item.id !== id)));
  }, []);

  const clearUnpinned = useCallback(() => {
    setEntries((prev) => saveQueryHistory(prev.filter((item) => item.pinned)));
  }, []);

  const filteredEntries = useMemo(() => {
    const q = normalizeSearch(searchQuery.trim());
    if (!q) return entries;
    return entries.filter(
      (entry) =>
        normalizeSearch(entry.question).includes(q) ||
        normalizeSearch(entry.answer_markdown).includes(q),
    );
  }, [entries, searchQuery]);

  const pinnedEntries = useMemo(
    () => filteredEntries.filter((entry) => entry.pinned),
    [filteredEntries],
  );

  const recentEntries = useMemo(
    () => filteredEntries.filter((entry) => !entry.pinned),
    [filteredEntries],
  );

  return {
    entries,
    pinnedEntries,
    recentEntries,
    searchQuery,
    setSearchQuery,
    addEntry,
    togglePin,
    deleteEntry,
    clearUnpinned,
  };
}
