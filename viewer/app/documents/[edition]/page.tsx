import { notFound } from "next/navigation";
import { EvidenceQuote } from "../../evidence-quote";
import { PolicyApiError, readApi } from "../../intake-api";
import { WorkbenchHeading } from "../../workbench-heading";
import { notes, type DocumentMetadata } from "../catalog";

type Impact = {
  gaps: string[];
  changes: {
    revision_id: string;
    predecessor_id: string;
    provision: string;
    evidence: { page: number | null; locator: string; quote: string };
  }[];
};

export default async function Document({ params }: { params: Promise<{ edition: string }> }) {
  const { edition } = await params;
  if (!/^[a-z0-9-]{1,80}$/.test(edition)) notFound();
  const [metadata, impact] = await Promise.allSettled([
    readApi<DocumentMetadata>(`/documents/${edition}`),
    readApi<Impact>(`/lineage/editions/${edition}/impact`),
  ]);
  if (metadata.status === "rejected") {
    if (metadata.reason instanceof PolicyApiError && metadata.reason.status === 404) notFound();
    return <main>
      <WorkbenchHeading title="Document workspace" />
      <p className="lineage-gap" role="status">The reviewed catalog is unavailable.</p>
    </main>;
  }
  const record = metadata.value;
  const note = notes[edition];

  return <main className="workbench">
    <WorkbenchHeading section="Document workspace" title={note?.title ?? edition}>
      <p>{record.issuer} · {record.notification_number}</p>
    </WorkbenchHeading>
    <div className="workspace">
      <section aria-labelledby="document-summary">
        <h2 id="document-summary">Summary and provenance</h2>
        {note && <>
          <p>{note.english}</p>
          <details className="workspace-translation">
            <summary>Read the summary in Hindi</summary>
            <p lang="hi">{note.hindi}</p>
          </details>
        </>}
        <ul className="runs">
          <li>Notification {record.notification_date}</li>
          <li>Gazette {record.gazette_date ?? "date unavailable"}</li>
          <li>Academic year starts in {record.first_academic_year}</li>
          <li><a href={record.snapshot_url}>Open the reviewed source snapshot</a><p>{record.locator}</p></li>
          <li><a href={record.source_url}>Official publication</a><p className="checksum">{record.sha256}</p></li>
        </ul>
        <p><a href={record.kind === "principal" ? "/ask" : "/investigate"}>
          {record.kind === "principal" ? "Ask about this regulation" : "Investigate a change in applicability"}
        </a></p>
      </section>
      <section aria-labelledby="document-source">
        <h2 id="document-source">Source and reviewed changes</h2>
        {record.source_format === "pdf" && (
          <iframe className="document-pdf" src={record.snapshot_url} title="Reviewed source PDF" />
        )}
        {impact.status === "rejected" ? <p className="lineage-gap">Lineage is unavailable.</p> : <>
          {impact.value.gaps.map((gap) => <p className="lineage-gap" key={gap}>{gap}</p>)}
          {!impact.value.gaps.length && !impact.value.changes.length && <p>No tracked replacement for this edition.</p>}
          <ul className="runs">
            {impact.value.changes.map((change) => <li key={change.revision_id}>
              <h3>{change.provision}</h3>
              <p className="secondary">Replaces {change.predecessor_id}</p>
              <a href={record.snapshot_url + (change.evidence.page ? `#page=${change.evidence.page}` : "")}>
                {change.evidence.locator}
              </a>
              <EvidenceQuote quote={change.evidence.quote} disclosure="Read source wording" />
            </li>)}
          </ul>
        </>}
      </section>
    </div>
  </main>;
}
