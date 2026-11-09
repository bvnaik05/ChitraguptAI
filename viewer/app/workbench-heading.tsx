import type { ReactNode } from "react";

export function WorkbenchHeading({ section, title, children }: {
  section: string;
  title: string;
  children?: ReactNode;
}) {
  return <>
    <header>
      <p className="eyebrow">ChitraguptAI / {section}</p>
      <h1>{title}</h1>
      {children}
      <nav className="lineage-links" aria-label="Policy tools">
        <a href="/documents">Catalog</a>
        <a href="/workspace">Workspace</a>
        <a href="/ask">Ask</a>
        <a href="/lineage">Lineage</a>
        <a href="/compare">Compare</a>
        <a href="/investigate">Investigate</a>
        <a href="/">Intake review</a>
      </nav>
    </header>
    <input id="compact" className="density" type="checkbox" />
    <label htmlFor="compact" className="density-label">Compact spacing</label>
  </>;
}
