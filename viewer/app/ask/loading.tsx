import { WorkbenchHeading } from "../workbench-heading";

export default function Loading() {
  return (
    <main aria-busy="true">
      <WorkbenchHeading section="Public policy corpus" title="Ask the 2020 regulation" />
      <p role="status">Finding source excerpts.</p>
    </main>
  );
}
