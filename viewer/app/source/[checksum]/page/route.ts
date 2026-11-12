import { proxySource } from "../../proxy";

export async function GET(request: Request, { params }: {
  params: Promise<{ checksum: string }>;
}) {
  const { checksum } = await params;
  const page = new URL(request.url).searchParams.get("page");
  if (!/^[a-f0-9]{64}$/.test(checksum) || !page || !/^[1-9][0-9]{0,2}$/.test(page) || Number(page) > 150) {
    return new Response(null, { status: 400 });
  }
  return proxySource(`/artifacts/${checksum}/page?page=${page}`);
}
