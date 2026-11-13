import { notFound, redirect } from "next/navigation";
import { EvidenceQuote } from "../../../evidence-quote";
import { PolicyApiError } from "../../../intake-api";
import { WorkbenchHeading } from "../../../workbench-heading";
import { workspaceApi } from "../../session";
import { CASE_ID, type CaseSummary } from "../case";
import { decideCase } from "./actions";

type Citation = { quote: string; locator: string; source_path: string };
type ComparisonSide = { evidence: { citation: Citation | null } };
type ReviewCase = CaseSummary & {
  evidence: {
    comparison?: { left: ComparisonSide; right: ComparisonSide };
    amendment?: { quote: string; locator: string };
    source_path?: string;
  };
  rationale: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
};

export default async function CaseDetail({ params, searchParams }: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ notice?: string }>;
}) {
  const [{ id }, { notice }] = await Promise.all([params, searchParams]);
  if (!CASE_ID.test(id)) notFound();
  let item: ReviewCase;
  try {
    item = await workspaceApi<ReviewCase>(`/cases/${id}`);
  } catch (error) {
    if (error instanceof PolicyApiError && error.status === 401) redirect("/workspace");
    if (error instanceof PolicyApiError && [404, 422].includes(error.status)) notFound();
    return <main>
      <WorkbenchHeading title="Review case" />
      <p className="lineage-gap" role="status">The review case is unavailable.</p>
    </main>;
  }
  const citations = caseCitations(item.evidence);

  return <main className="workbench">
    <WorkbenchHeading section="Department case dashboard" title={`Review case ${id}`}>
      <p>{item.owner} · {item.disposition ?? "Open"}</p>
    </WorkbenchHeading>
    <div className="workspace">
      <section aria-label="Saved case evidence">
        <h2>Finding and evidence</h2>
        <p>{item.subject_id} · {item.rule_version}</p>
        <p className="secondary">{item.revision_id}</p>
        {!citations.length && <p>No source excerpt was saved for this case.</p>}
        <ul className="runs">
          {citations.map((citation, index) => <li key={index}>
            <h3>{citation.locator}</h3>
            <EvidenceQuote quote={citation.quote} />
            {/^\/lineage\/sources\/[a-z0-9-]+\/[0-9a-f]{64}(#page=[1-9]\d*)?$/.test(citation.source_path)
              && <a href={citation.source_path}>Open the pinned source</a>}
          </li>)}
        </ul>
      </section>
      <section aria-label="Case disposition">
        <h2>Disposition</h2>
        {notice && <p className="lineage-gap" role="status">
          {notice === "resolved" ? "A disposition was already saved."
            : notice === "invalid" ? "Choose a disposition and enter a rationale." : "The change could not be saved."}
        </p>}
        {item.disposition ? <>
          <p>{item.disposition} · {item.resolved_by} · {item.resolved_at?.slice(0, 10)}</p>
          <p className="discussion-comment">{item.rationale}</p>
        </> : <form action={decideCase} className="policy-question lineage-form">
          <input type="hidden" name="case" value={id} />
          <label>Decision
            <select name="disposition" defaultValue="" required>
              <option value="" disabled>Choose a disposition</option>
              <option value="accepted">Accept finding</option>
              <option value="dismissed">Dismiss finding</option>
            </select>
          </label>
          <label htmlFor="rationale">Rationale</label>
          <textarea id="rationale" name="rationale" maxLength={500} rows={3} required />
          <div><button>Save disposition</button></div>
        </form>}
      </section>
    </div>
  </main>;
}

function caseCitations(evidence: ReviewCase["evidence"]): Citation[] {
  if (evidence.comparison) {
    return [evidence.comparison.left.evidence.citation, evidence.comparison.right.evidence.citation]
      .filter((citation): citation is Citation => citation !== null);
  }
  if (evidence.amendment && evidence.source_path) {
    return [{ ...evidence.amendment, source_path: evidence.source_path }];
  }
  return [];
}
