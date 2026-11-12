import { proxySource } from "../../../../source/proxy";

export async function GET(_: Request, { params }: {
  params: Promise<{ edition: string; checksum: string }>;
}) {
  const { edition, checksum } = await params;
  if (!/^[a-z0-9][a-z0-9-]{0,79}$/.test(edition) || !/^[a-f0-9]{64}$/.test(checksum)) {
    return new Response(null, { status: 400 });
  }
  return proxySource(`/lineage/sources/${edition}/${checksum}`);
}
