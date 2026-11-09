import { cookies } from "next/headers";
import { PolicyApiError, readApi } from "../intake-api";

export const WORKSPACE_COOKIE = "policy_workspace";
export const SLUG = /^[a-z0-9][a-z0-9-]{0,79}$/;

export type Actor = { id: string; department: string; role: "reader" | "reviewer" | "administrator" };
export type PolicySummary = { id: string; title: string; department: string; can_manage: boolean };

export async function workspaceApi<T>(path: string, init: RequestInit = {}, credential?: string) {
  const token = credential ?? (await cookies()).get(WORKSPACE_COOKIE)?.value;
  if (!token) throw new PolicyApiError(401);
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token}`);
  if (init.body) headers.set("Content-Type", "application/json");
  return readApi<T>(`/workspace${path}`, { ...init, headers });
}
