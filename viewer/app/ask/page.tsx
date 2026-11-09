import { readApi } from "../intake-api";

type Answer = {
  status: "supported" | "excerpts" | "evidence_gap" | "invalid_output" | "dependency_error";
  detail: string;
  citations: { id: string; quote: string; sha256: string; page: number }[];
};

const labels = {
  supported: "Verified answer",
  excerpts: "Candidate excerpts",
  evidence_gap: "Evidence gap",
  invalid_output: "Citations could not be verified",
  dependency_error: "Answer unavailable",
};

export default async function Ask({
  searchParams,
}: {
  searchParams: Promise<{ q?: string }>;
}) {
  const { q } = await searchParams;
  const question = typeof q === "string" ? q.trim() : "";
  let answer: Answer | undefined;
  if (question && question.length <= 240) {
    try {
      answer = await readApi<Answer>("/answer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      }, 55000);
    } catch {
      answer = { status: "dependency_error", detail: "The policy API could not complete the request.", citations: [] };
    }
  }

  const first = answer?.citations[0];
  return (
    <main>
      <header>
        <p className="eyebrow">ChitraguptAI / Public policy corpus</p>
        <h1>Ask the 2020 regulation</h1>
        <p>Find excerpts in the original UGC Open and Distance Learning and Online Programmes regulation.</p>
        <nav className="lineage-links" aria-label="Policy tools">
          <a href="/">Intake review</a>
          <a href="/lineage">Regulation 3 lineage</a>
          <a href="/investigate">Investigate a policy change</a>
        </nav>
      </header>
      <form className="policy-question" action="/ask">
        <label htmlFor="question">Question</label>
        <div>
          <input id="question" name="q" defaultValue={question} required maxLength={240}
            placeholder="How often is a third-party academic audit required?" />
          <button type="submit">Find evidence</button>
        </div>
      </form>
      {question.length > 240 && <p role="alert">Enter a question with 240 characters or fewer.</p>}
      <input id="compact" className="density" type="checkbox" />
      <label htmlFor="compact" className="density-label">Compact spacing</label>
      {answer && (
        <div className={first ? "workspace" : undefined}>
          <section aria-labelledby="answer-title">
            <h2 id="answer-title">{labels[answer.status]}</h2>
            <p>{answer.detail}</p>
            {first && <ol className="runs">
              {answer.citations.map((citation) => (
                <li key={citation.id}>
                  <blockquote>{citation.quote}</blockquote>
                  <a href={`/?version=${citation.sha256}&page=${citation.page}#source`}>
                    Open PDF page {citation.page}
                  </a>
                </li>
              ))}
            </ol>}
          </section>
          {first && <section aria-labelledby="page-title">
            <h2 id="page-title">PDF page {first.page}</h2>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={`/source/${first.sha256}/page?page=${first.page}`} alt={`Original PDF page ${first.page}`} />
          </section>}
        </div>
      )}
    </main>
  );
}
