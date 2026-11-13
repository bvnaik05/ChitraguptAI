export function EvidenceQuote({ quote, disclosure, ruleChange }: {
  quote: string;
  disclosure?: string;
  ruleChange?: { start: number; end: number };
}) {
  const amendmentStart = /(?<=namely:)\s*[-—–]?\s*(?=[“"]Provided (?:further )?that\b)/i.exec(quote);
  const provisionStart = amendmentStart ? amendmentStart.index + amendmentStart[0].length : 0;
  const body = ruleChange && ruleChange.start >= provisionStart ? <>
    {quote.slice(provisionStart, ruleChange.start)}<mark>{quote.slice(ruleChange.start, ruleChange.end)}</mark>{quote.slice(ruleChange.end)}
  </> : quote.slice(provisionStart);
  const passage = <blockquote>{provisionStart > 0 && <span className="amendment-introduction">
    {quote.slice(0, provisionStart)}
  </span>}{body}</blockquote>;

  return disclosure ? <details className="passage-disclosure">
    <summary>{disclosure}</summary>
    {passage}
  </details> : passage;
}
