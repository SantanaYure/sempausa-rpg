import { apiRequest } from "@/services/apiClient";
import type { Workspace } from "@/types/api";

export async function createWorkspace(name = "Minha Mesa"): Promise<Workspace> {
  return apiRequest<Workspace>("/workspaces", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
}
