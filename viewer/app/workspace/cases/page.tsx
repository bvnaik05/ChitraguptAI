import { redirect } from "next/navigation";
import { PolicyApiError } from "../../intake-api";
import { WorkbenchHeading } from "../../workbench-heading";
import { workspaceApi, type Actor } from "../session";
import type { CaseSummary } from "./case";

export default async function DepartmentDashboard({ searchParams }: {
  searchParams: Promise<{ department?: string }>;
}) {
  const { department } = await searchParams;
  let cases: CaseSummary[];
  try {
    const actor = await workspaceApi<Actor>("/session");
    if (actor.role === "reader") {
      cases = [];
    } else {
      cases = await workspaceApi<CaseSummary[]>("/cases");
    }
  } catch (error) {
    if (error instanceof PolicyApiError && error.status === 401) redirect("/workspace");
    return <main>
      <WorkbenchHeading title="Department case dashboard" />
      <p className="lineage-gap" role="status">Review cases are unavailable.</p>
    </main>;
  }
  const departments = [...new Set(cases.map((item) => item.owner))].sort();
  const selected = department && departments.includes(department) ? department : "";
  const visible = selected ? cases.filter((item) => item.owner === selected) : cases;

  return <main className="workbench">
    <WorkbenchHeading section="Restricted workspace" title="Department case dashboard">
      <p>Review the latest cases available to your account.</p>
    </WorkbenchHeading>
    <div className="workbench-content">
      {departments.length > 1 && <form className="policy-question lineage-form">
        <div>
          <label>Department
            <select name="department" defaultValue={selected}>
              <option value="">All available departments</option>
              {departments.map((owner) => <option key={owner}>{owner}</option>)}
            </select>
          </label>
          <button>Filter cases</button>
        </div>
      </form>}
      <h2>Review cases</h2>
      {!visible.length && <p>No cases are available to this account.</p>}
      <ul className="runs">
        {visible.map((item) => <li key={item.id}>
          <h3><a href={`/workspace/cases/${item.id}`}>{item.subject_id}</a> <span>{item.disposition ?? "Open"}</span></h3>
          <p>{item.owner} · {item.rule_version} · {item.opened_at.slice(0, 10)}</p>
        </li>)}
      </ul>
    </div>
  </main>;
}
