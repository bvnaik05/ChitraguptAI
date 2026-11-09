import { readApi } from "./intake-api";

type Artifact = {
  edition_id: string;
  issuer: string;
  notification_date: string;
  sha256: string;
  source_url: string;
};

type Run = {
  id: string;
  method: "native" | "layout";
  status: "ready" | "needs_ocr" | "partial" | "failed";
  detail: string | null;
  parser_version: string;
  decision: "accepted" | "rejected" | null;
  reviewer: string | null;
  evidence: { value: string; page: number } | null;
  evidence_error?: string;
};

const labels = {
  ready: "Ready",
  needs_ocr: "Needs OCR",
  partial: "Partial result",
  failed: "Failed",
};

export default async function Intake({
  searchParams,
}: {
  searchParams: Promise<{ version?: string; page?: string }>;
}) {
  const query = await searchParams;
  let artifacts: Artifact[];
  let selected: Artifact | undefined;
  let runs: Run[] = [];
  try {
    artifacts = await readApi<Artifact[]>("/artifacts");
    selected = query.version
      ? artifacts.find((artifact) => artifact.sha256 === query.version)
      : artifacts[0];
    if (selected) {
      runs = await readApi<Run[]>("/artifacts/" + selected.sha256 + "/extractions");
    }
  } catch {
    return <main><h1>Intake review</h1><p>The intake API is unavailable. Reload to retry.</p></main>;
  }

  if (!selected) {
    return <main><h1>Intake review</h1><p>No matching source version is registered.</p><a href="/">View latest version</a></main>;
  }

  const checksum = selected.sha256;
  const page = query.page && /^[1-9][0-9]{0,2}$/.test(query.page) && Number(query.page) <= 150
    ? Number(query.page)
    : runs.find((run) => run.evidence)?.evidence?.page ?? 1;

  return (
    <main>
      <header>
        <p className="eyebrow">ChitraguptAI / Public policy corpus</p>
        <h1>Intake review</h1>
        <p>{selected.issuer} · {selected.notification_date}</p>
        <nav className="lineage-links" aria-label="Policy tools">
          <a href="/ask">Ask about the 2020 regulation</a>
          <a href="/lineage">Regulation 3 lineage</a>
          <a href="/investigate">Investigate a policy change</a>
        </nav>
      </header>
      <input id="compact" className="density" type="checkbox" />
      <label htmlFor="compact" className="density-label">Compact spacing</label>
      <div className="workspace">
        <section aria-labelledby="catalog">
          <h2 id="catalog">Source version</h2>
          <p>{selected.edition_id}</p>
          <p className="checksum">{checksum}</p>
          <a href={selected.source_url}>Official publication</a>
          {artifacts.length > 1 && <ul aria-label="Source versions">
            {artifacts.map((artifact) => <li key={artifact.sha256}>
              <a href={"/?version=" + artifact.sha256} aria-current={artifact.sha256 === checksum ? "page" : undefined}>
                {artifact.sha256.slice(0, 12)}
              </a>
            </li>)}
          </ul>}
          <h2>Extraction runs</h2>
          {runs.length === 0 && <p>No extraction runs yet.</p>}
          <ul className="runs">
            {runs.map((run) => (
              <li key={run.id}>
                <h3>{run.method === "native" ? "Native text" : "OCR and layout"} <span>{labels[run.status]}</span></h3>
                <p className="secondary">{run.parser_version}</p>
                {run.detail && <p>{run.detail}</p>}
                {run.evidence_error && <p>{run.evidence_error}</p>}
                {run.evidence && (
                  <>
                    <p className="secondary">Proposed notification number</p>
                    <a href={`/?version=${checksum}&page=${run.evidence.page}#source`}>{run.evidence.value} · PDF page {run.evidence.page}</a>
                    <p>{run.decision ? `${run.decision} by ${run.reviewer}` : "Awaiting review"}</p>
                    <p className="checksum">Run {run.id}</p>
                  </>
                )}
              </li>
            ))}
          </ul>
        </section>
        <section id="source" aria-labelledby="page-title">
          <h2 id="page-title">PDF page {page}</h2>
          {/* The source page is rendered by the intake API. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={`/source/${checksum}/page?page=${page}`} alt={`Original PDF page ${page}`} />
        </section>
      </div>
    </main>
  );
}
