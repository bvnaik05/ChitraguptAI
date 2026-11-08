export async function readApi<T>(path: string, init: RequestInit = {}, timeout = 20000): Promise<T> {
  const response = await fetch("http://127.0.0.1:8000" + path, {
    ...init,
    cache: "no-store",
    signal: AbortSignal.timeout(timeout),
  });
  if (!response.ok) throw new Error("Policy API request failed.");
  return response.json();
}
