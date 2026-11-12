import { apiOrigin } from "../intake-api";

export async function proxySource(path: string) {
  try {
    const response = await fetch(apiOrigin() + path, {
      cache: "no-store",
      headers: { "tunnl-skip-browser-warning": "1" },
      signal: AbortSignal.timeout(20000),
    });
    if (!response.ok) return new Response(null, { status: response.status });
    const contentType = response.headers.get("Content-Type") ?? "application/octet-stream";
    const headers = new Headers({
      "Content-Type": contentType,
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    });
    if (contentType.startsWith("text/html")) headers.set("Content-Security-Policy", "sandbox");
    return new Response(response.body, {
      headers,
    });
  } catch {
    return new Response(null, { status: 503 });
  }
}
