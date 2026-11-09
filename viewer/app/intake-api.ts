export class PolicyApiError extends Error {
  constructor(readonly status: number) {
    super("Policy API request failed.");
  }
}

export function apiOrigin() {
  return process.env.CHITRAGUPT_API_ORIGIN ?? "http://127.0.0.1:8000";
}

export async function readApi<T>(path: string, init: RequestInit = {}, timeout = 20000): Promise<T> {
  const response = await fetch(apiOrigin() + path, {
    ...init,
    cache: "no-store",
    signal: AbortSignal.timeout(timeout),
  });
  if (!response.ok) throw new PolicyApiError(response.status);
  return response.json();
}
