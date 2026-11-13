type RevisionCitation = { revision_id: string; quote: string };

const reviewedProvisos = [
  "ugc-odl-online-3-a-i-proviso-1",
  "ugc-odl-online-3-b-a-proviso-2",
  "ugc-odl-online-3-b-b-ii-proviso-1",
];

// The reviewed versions of these three provisos share the same validity and follow-up terms.
const reviewedTerms = {
  2020: "academic session 2020-2021 (session beginning July, 2020 and January, 2021) only and shall be reviewed subsequently by the Commission for the academic session 2021-2022 (session beginning July 2021) and onwards",
  2021: "next three academic years i.e. 2021-2022, 2022-2023, 2023-2024. Thereafter shall be reviewed by the Commission for the academic session 2024-2025 (session beginning July 2024) and onwards",
  2024: "academic session beginning July-August, 2024 and onwards, unless notified otherwise",
};

export function ruleChanges(provisionId: string, left: RevisionCitation, right: RevisionCitation) {
  if (!reviewedProvisos.includes(provisionId) || left.revision_id === right.revision_id) return null;

  const first = findTerms(provisionId, left);
  const second = findTerms(provisionId, right);
  return first && second ? { left: first, right: second } : null;
}

function findTerms(provisionId: string, citation: RevisionCitation) {
  for (const [year, terms] of Object.entries(reviewedTerms)) {
    if (citation.revision_id !== `${provisionId}@${year}`) continue;

    // The extraction sometimes uses a noncharacter for the dash in July-August.
    const normalizedQuote = citation.quote.replace(/[\ufffe\uffff]/g, "-");
    const anchor = "shall be valid for " + terms;
    const index = normalizedQuote.indexOf(anchor);
    if (index < 0 || !/^[.:][”"]?$/.test(normalizedQuote.slice(index + anchor.length))) return null;
    return { start: index + anchor.length - terms.length, end: index + anchor.length };
  }
  return null;
}
