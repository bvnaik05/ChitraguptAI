export type CaseSummary = {
  id: string;
  revision_id: string;
  subject_id: string;
  rule_version: string;
  owner: string;
  opened_at: string;
  disposition: "accepted" | "dismissed" | null;
};

export const CASE_ID = /^[1-9][0-9]{0,18}$/;
