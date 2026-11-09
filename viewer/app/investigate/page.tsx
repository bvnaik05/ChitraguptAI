import { readApi } from "../intake-api";

type Investigation = {
  status: "supported" | "partial" | "clarification" | "evidence_gap" | "dependency_error";
  detail: string;
  academic_year?: number | null;
  citations: {
    id: string;
    quote: string;
    locator: string;
    source_path: string;
    first_year: number | null;
  }[];
  gaps: string[];
  trace?: {
    run_id: string;
    tools: { step: "identifier" | "applicable" | "predecessor"; outcome: string }[];
  };
};

const labels = {
  supported: "Verified evidence",
  partial: "Partial result",
  clarification: "More detail needed",
  evidence_gap: "Evidence gap",
  dependency_error: "Investigation unavailable",
};

const toolLabels = {
  identifier: "Look up the notification",
  applicable: "Verify the applicable wording",
  predecessor: "Follow the amendment to the earlier wording",
};

const examples = [
  "How did Regulation 3(A)(i), first proviso change in 2024?",
  "Show the ODL eligibility threshold in 2024",
  "Notification 1-1/2020 (DEB-I)",
];

export default async function Investigate({
  searchParams,
}: {
  searchParams: Promise<{ q?: string }>;
}) {
  const { q } = await searchParams;
  const question = typeof q === "string" ? q.trim() : "";
  let result: Investigation | undefined;
  if (question && question.length <= 240) {
    try {
      result = await readApi<Investigation>("/investigate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      }, 23000);
    } catch {
      result = {
        status: "dependency_error", detail: "The policy API could not complete the request.", citations: [], gaps: [],
      };
    }
  }

  return (
    <main className="lineage-page">
      <header>
        <p className="eyebrow">ChitraguptAI / Public policy corpus</p>
        <h1>Investigate a policy change</h1>
        <p>Trace a reviewed Regulation 3 proviso to the wording it replaced, or look up the 2020 notification.</p>
        <nav className="lineage-links" aria-label="Policy tools">
          <a href="/">Intake review</a>
          <a href="/ask">Ask the 2020 regulation</a>
          <a href="/lineage">Regulation 3 lineage</a>
        </nav>
      </header>
      <form className="policy-question" action="/investigate">
        <label htmlFor="question">Question</label>
        <div>
          <input id="question" name="q" defaultValue={question} required maxLength={240}
            placeholder={examples[0]} />
          <button type="submit">Investigate</button>
        </div>
      </form>
      {question.length > 240 && <p role="alert">Enter a question with 240 characters or fewer.</p>}
      {(!result || result.status === "clarification") && (
        <ul aria-label="Example questions">
          {examples.map((example) => <li key={example}>
            <a href={`/investigate?q=${encodeURIComponent(example)}`}>{example}</a>
          </li>)}
        </ul>
      )}
      <input id="compact-investigation" className="density" type="checkbox" />
      <label htmlFor="compact-investigation" className="density-label">Compact spacing</label>
      {result && (
        <div className="workspace">
          <section aria-labelledby="investigation-result">
            <h2 id="investigation-result">{labels[result.status]}</h2>
            {result.academic_year != null && <p className="secondary">
              Academic year {result.academic_year}–{result.academic_year + 1}
            </p>}
            <p>{result.detail}</p>
            {!!result.gaps.length && <ul className="lineage-gap">
              {result.gaps.map((gap) => <li key={gap}>{gap}</li>)}
            </ul>}
            {result.trace && <details>
              <summary>Investigation steps</summary>
              {result.trace.tools.length ? <ol>
                {result.trace.tools.map(({ step, outcome }) => <li key={step}>
                  {toolLabels[step]} · {outcome.replaceAll("_", " ")}
                </li>)}
              </ol> : <p>Evidence lookups did not start.</p>}
              <p className="checksum">Run {result.trace.run_id}</p>
            </details>}
          </section>
          {!!result.citations.length && <section aria-labelledby="investigation-evidence">
            <h2 id="investigation-evidence">Source evidence</h2>
            <ol className="runs">
              {result.citations.map((citation) => (
                <li key={citation.id}>
                  {citation.first_year != null && <h3>Wording from {citation.first_year}</h3>}
                  <blockquote>{citation.quote.replaceAll("\uffff", "-")}</blockquote>
                  <a href={citation.source_path.replace(/^\/artifacts\//, "/source/")}>{citation.locator}</a>
                </li>
              ))}
            </ol>
          </section>}
        </div>
      )}
    </main>
  );
}
