import type { ReactNode } from "react";

export function WorkbenchHeading({ section, title, children }: {
  section?: string;
  title: string;
  children?: ReactNode;
}) {
  return (
    <header className="workbench-heading">
      {section && <p className="eyebrow">{section}</p>}
      <h1>{title}</h1>
      {children}
    </header>
  );
}
