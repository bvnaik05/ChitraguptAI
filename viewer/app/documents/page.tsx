import { readApi } from "../intake-api";
import { EvidenceQuote } from "../evidence-quote";
import { WorkbenchHeading } from "../workbench-heading";
import { notes, type DocumentMetadata } from "./catalog";

type Passage = { id: string; page: number; text: string; page_url: string };

export default async function Documents({ searchParams }: {
  searchParams: Promise<{ q?: string }>;
}) {
  const { q } = await searchParams;
  const query = typeof q === "string" ? q.trim() : "";
  const [catalog, search] = await Promise.allSettled([
    readApi<DocumentMetadata[]>("/documents"),
    query && query.length <= 240
      ? readApi<Passage[]>(`/search?${new URLSearchParams({ q: query })}`, {}, 25000)
      : Promise.resolve(null),
  ]);

  return <main className="workbench">
    <WorkbenchHeading section="Public catalog" title="Policy documents">
      <p>Browse the reviewed UGC editions or search passages from the original regulation.</p>
    </WorkbenchHeading>
    <div className="workbench-content">
      <form className="policy-question">
        <label htmlFor="public-search">Search the 2020 regulation</label>
        <div>
          <input id="public-search" name="q" maxLength={240} defaultValue={query.slice(0, 240)} required />
          <button>Search passages</button>
        </div>
      </form>
      {query && <section aria-label="Search results">
        <h2>Passage results</h2>
        {query.length > 240 && <p>Enter up to 240 characters.</p>}
        {search.status === "rejected" && <p className="lineage-gap">Public search is unavailable.</p>}
        {search.status === "fulfilled" && search.value && (
          search.value.length ? <ol className="runs">
            {search.value.map((hit) => <li key={hit.id}>
              <a href={hit.page_url.replace(/^\/artifacts\//, "/source/")}>PDF page {hit.page}</a>
              <EvidenceQuote quote={hit.text} />
            </li>)}
          </ol> : <p>No matching public passages.</p>
        )}
      </section>}
      <h2>Reviewed editions</h2>
      {catalog.status === "rejected" ? <p className="lineage-gap">The catalog is unavailable.</p>
        : catalog.value.length ? <ul className="runs">
          {catalog.value.map((edition) => <li key={edition.edition_id}>
            <h3><a href={`/documents/${edition.edition_id}`}>{notes[edition.edition_id]?.title ?? edition.edition_id}</a></h3>
            <p>{edition.issuer} · {edition.notification_date} · {edition.notification_number}</p>
          </li>)}
        </ul> : <p>No reviewed editions are available.</p>}
    </div>
  </main>;
}
