import { readApi } from "../intake-api";
import { EvidenceQuote } from "../evidence-quote";
import { WorkbenchHeading } from "../workbench-heading";
import { ruleChanges } from "./rule-changes";

type Provision = { id: string; label: string };
type Scope = { provision_id: string; academic_year: number };
type Side = {
  scope: Scope;
  evidence: {
    detail: string;
    gaps: string[];
    citation: {
      id: string; revision_id: string; quote: string; locator: string; source_path: string; first_year: number; end_year: number | null;
    } | null;
  };
};
type Disposition = "same_revision" | "succession" | "different_provisions" | "evidence_gap" | "dependency_error";
type Comparison = { disposition: Disposition; left: Side; right: Side };
type SearchParams = Record<string, string | string[] | undefined>;

const sides = ["left", "right"] as const;
const outcomes: Record<Disposition, string> = {
  same_revision: "Same reviewed revision",
  succession: "Reviewed amendment succession",
  different_provisions: "Different provisions",
  evidence_gap: "Evidence gap",
  dependency_error: "Evidence service unavailable",
};

export default async function Compare({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const query = await searchParams;
  let provisions: Provision[];
  try {
    provisions = await readApi<Provision[]>("/lineage/provisions");
  } catch {
    return <main>
      <WorkbenchHeading title="Compare provisions" />
      <p className="lineage-gap" role="status">The public provision list is unavailable.</p>
    </main>;
  }
  const scopes = {
    left: readScope(query.leftProvision, query.leftYear, provisions),
    right: readScope(query.rightProvision, query.rightYear, provisions),
  };
  let comparison: Comparison | undefined;
  let error: string | undefined;
  if (query.run === "1") {
    if (!scopes.left || !scopes.right) {
      error = "Choose two listed provisions and start years from 2020 through 2100.";
    } else {
      try {
        comparison = await readApi<Comparison>("/lineage/compare", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(scopes),
        }, 40000);
      } catch {
        error = "The comparison is unavailable. Try again.";
      }
    }
  }

  const leftCitation = comparison?.left.evidence.citation;
  const rightCitation = comparison?.right.evidence.citation;
  const changes = comparison?.disposition === "succession" && leftCitation && rightCitation
    ? ruleChanges(comparison.left.scope.provision_id, leftCitation, rightCitation)
    : null;

  return <main className="workbench">
    <WorkbenchHeading section="Reviewed public provisions" title="Compare provisions">
      <p>Read the wording and source for two provisions or academic sessions.</p>
    </WorkbenchHeading>
    <div className="workbench-content">
      <form className="policy-question lineage-form">
        <input type="hidden" name="run" value="1" />
        {sides.map((side, index) => <fieldset className="comparison-fields" key={side}>
          <legend>{index === 0 ? "First scope" : "Second scope"}</legend>
          <div>
            <label>Provision
              <select name={`${side}Provision`} defaultValue={scopes[side]?.provision_id ?? provisions[0]?.id}>
                {provisions.map((provision) => <option key={provision.id} value={provision.id}>{provision.label}</option>)}
              </select>
            </label>
            <label>Academic year starts in
              <input name={`${side}Year`} type="number" min={2020} max={2100}
                     defaultValue={scopes[side]?.academic_year ?? (index === 0 ? 2021 : 2024)} required />
            </label>
          </div>
        </fieldset>)}
        <div><button disabled={!provisions.length}>Compare wording</button></div>
      </form>
      {error && <p className="lineage-gap" role="status">{error}</p>}
      {comparison && <section aria-labelledby="comparison-result">
        <h2 id="comparison-result">{outcomes[comparison.disposition]}</h2>
        {changes && <p className="comparison-note"><mark>Rule change</mark> The highlighted passages show when the requirements apply and what happens afterward.</p>}
        {comparison.disposition === "succession" && !changes &&
          <p className="comparison-note">Read both sources to identify changes in the rule.</p>}
        <div className="comparison-result">
          {sides.map((side) => {
            const { scope, evidence } = comparison[side];
            const citation = evidence.citation;
            const title = provisions.find(({ id }) => id === scope.provision_id)?.label ?? scope.provision_id;
            return <article key={side}>
              <h3>{title} · {scope.academic_year}–{scope.academic_year + 1}</h3>
              {!citation && <p>{evidence.detail}</p>}
              {citation && <>
                <p className="secondary">Starts in {citation.first_year}
                  {citation.end_year !== null && ` · Ends before ${citation.end_year}`}</p>
                <EvidenceQuote quote={citation.quote.replace(/[\ufffe\uffff]/g, "-")} ruleChange={changes?.[side]} />
                <a href={citation.source_path}>{citation.locator}</a>
              </>}
              {evidence.gaps.length > 0 && <ul>{evidence.gaps.map((gap) => <li key={gap}>{gap}</li>)}</ul>}
            </article>;
          })}
        </div>
      </section>}
    </div>
  </main>;
}

function readScope(provision: SearchParams[string], year: SearchParams[string], options: Provision[]): Scope | null {
  if (typeof year !== "string" || !/^[0-9]{4}$/.test(year)) return null;
  if (typeof provision !== "string" || !options.some(({ id }) => id === provision)) return null;
  const academicYear = Number(year);
  return academicYear >= 2020 && academicYear <= 2100 ? { provision_id: provision, academic_year: academicYear } : null;
}
