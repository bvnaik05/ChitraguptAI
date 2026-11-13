import { WorkbenchHeading } from "../workbench-heading";

export default function Loading() {
  return (
    <main aria-busy="true">
      <WorkbenchHeading section="Public policy corpus" title="Investigate a policy change" />
      <p role="status">Checking the reviewed sources.</p>
    </main>
  );
}
