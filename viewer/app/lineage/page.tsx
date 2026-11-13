import { readApi } from "../intake-api";
import { EvidenceQuote } from "../evidence-quote";
import { WorkbenchHeading } from "../workbench-heading";

type Provision = { id: string; label: string };
type Source = {
  edition_id: string;
  locator: string;
  notification_date: string;
  gazette_date: string | null;
  source_url: string;
  snapshot_url: string;
};
type Revision = {
  id: string;
  first_year: number;
  source: Source;
  evidence: Evidence & { quote: string };
};
type Evidence = { locator: string; page: number | null };
type History = {
  provision: string;
  applicable: Revision | null;
  revisions: Revision[];
  amendments: { from: string; to: string }[];
  reviewed_sources: Source[];
  gaps: string[];
};
type Impact = {
  source: Source | null;
  changes: {
    provision_id: string;
    provision: string;
    evidence: Evidence;
    dependents: { policy_id: string; policy: string; evidence: string }[];
  }[];
  gaps: string[];
};

export default async function Lineage({
  searchParams,
}: {
  searchParams: Promise<{ provision?: string; academic_year?: string }>;
}) {
  const params = await searchParams;
  const provisions = await readApi<Provision[]>("/lineage/provisions").catch(() => []);
  const selectedId = params.provision ?? "ugc-odl-online-3-a-i-proviso-1";
  const selected = provisions.find(({ id }) => id === selectedId) ?? provisions[0];
  const year = params.academic_year === undefined ? 2024 : Number(params.academic_year);
  const validYear = Number.isInteger(year) && year >= 2020 && year <= 2100;
  const [history, impact] = await Promise.all([
    selected && validYear
      ? readApi<History>(`/lineage/provisions/${selected.id}?academic_year=${year}`).catch(() => null)
      : null,
    readApi<Impact>("/lineage/editions/ugc-odl-online-2024/impact").catch(() => null),
  ]);

  return (
    <main className="lineage-page">
      <WorkbenchHeading section="Public policy corpus" title="Regulation 3 lineage">
        <p>Find wording for an academic year, trace amendments, and see affected policies in the reviewed 2020–2024 corpus.</p>
      </WorkbenchHeading>
      <form className="policy-question lineage-form" action="/lineage">
        <div>
          <label>Provision
            <select name="provision" defaultValue={selected?.id} required disabled={!selected}>
              {provisions.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
            </select>
          </label>
          <label>Academic year starts in
            <input name="academic_year" type="number" min={2020} max={2100} defaultValue={validYear ? year : ""} required />
          </label>
          <button type="submit" disabled={!selected}>Find wording</button>
        </div>
      </form>

      <div className="workspace lineage-results">
        <section aria-labelledby="applicability">
          <h2 id="applicability">Applicable wording</h2>
          {validYear && <p className="lineage-year">Academic year {year}–{year + 1}</p>}
          {!validYear && <p role="alert">Enter a starting year between 2020 and 2100.</p>}
          {validYear && !history && <p role="alert">The reviewed lineage catalog is unavailable.</p>}
          {history?.applicable && <>
            <h3>{history.provision}</h3>
            <EvidenceQuote quote={history.applicable.evidence.quote.replace(/[\ufffe\uffff]/g, "-")} />
            <EvidenceLink source={history.applicable.source} evidence={history.applicable.evidence} />
          </>}
          {history && <Gaps gaps={history.gaps} />}
          {!!history?.reviewed_sources.length && (
            <details>
              <summary>Reviewed editions and dates</summary>
              <ul className="runs">
                {history.reviewed_sources.map((source) => (
                  <li key={source.edition_id}>
                    <a href={source.source_url}>{source.locator}</a>
                    <span className="secondary">Notification {source.notification_date}
                      {source.gazette_date && ` · Gazette ${source.gazette_date}`}</span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>

        <section aria-labelledby="history">
          <h2 id="history">Revision history</h2>
          {history && <ol className="runs">
            {history.revisions.map((revision) => {
              const prior = history.amendments.find(({ from }) => from === revision.id)?.to;
              const predecessor = history.revisions.find(({ id }) => id === prior);
              const applies = history.applicable?.id === revision.id;
              const session = `${revision.first_year}–${revision.first_year + 1}`;
              return (
                <li key={revision.id}>
                  <h3>{session}{applies && <span>Applies to selected year</span>}</h3>
                  {predecessor && <p className="secondary">Replaces the {predecessor.first_year} wording</p>}
                  <EvidenceLink source={revision.source} evidence={revision.evidence} />
                  {applies ? <a href="#applicability">Jump to applicable wording</a> :
                    <EvidenceQuote quote={revision.evidence.quote.replace(/[\ufffe\uffff]/g, "-")}
                      disclosure={`Read ${session} wording`} />}
                </li>
              );
            })}
          </ol>}
        </section>
      </div>

      <section className="lineage-impact" aria-labelledby="impact">
        <h2 id="impact">2024 amendment impact</h2>
        {!impact && <p role="alert">The impact lookup is unavailable.</p>}
        {impact && <Gaps gaps={impact.gaps} />}
        {impact && <ul className="runs">
          {impact.changes.map((change) => (
            <li key={change.provision_id}>
              <h3><a href={`/lineage?provision=${change.provision_id}&academic_year=2024`}>{change.provision}</a></h3>
              {impact.source && <EvidenceLink source={impact.source} evidence={change.evidence} />}
              {change.dependents.map((policy) => (
                <div key={policy.policy_id}>
                  <p>{policy.policy} <span className="secondary">(synthetic)</span></p>
                  <EvidenceQuote quote={policy.evidence} />
                </div>
              ))}
            </li>
          ))}
        </ul>}
      </section>
    </main>
  );
}

function EvidenceLink({ source, evidence }: { source: Source; evidence: Evidence }) {
  return <a href={evidence.page ? `${source.snapshot_url}#page=${evidence.page}` : source.source_url}>
    {evidence.locator}{evidence.page && ` · PDF page ${evidence.page}`}
  </a>;
}

function Gaps({ gaps }: { gaps: string[] }) {
  if (!gaps.length) return null;
  return <div role="status" className="lineage-gap">
    <h3>Evidence gap</h3>
    <ul>{gaps.map((gap) => <li key={gap}>{gap}</li>)}</ul>
  </div>;
}
