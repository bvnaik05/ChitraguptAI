export class PolicyApiError extends Error {
  constructor(readonly status: number) {
    super("Policy API request failed.");
  }
}

export function apiOrigin() {
  const configured = process.env.CHITRAGUPT_API_ORIGIN;
  if (process.env.VERCEL !== "1") {
    return configured ?? "http://127.0.0.1:8000";
  }

  const url = configured && URL.canParse(configured) ? new URL(configured) : null;
  if (!url || url.protocol !== "https:" || url.username || url.password ||
      url.pathname !== "/" || url.search || url.hash) {
    throw new Error("Set CHITRAGUPT_API_ORIGIN to the pilot backend's HTTPS origin on Vercel.");
  }
  return url.origin;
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
