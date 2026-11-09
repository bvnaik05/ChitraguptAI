import { PolicyApiError } from "../intake-api";
import { WorkbenchHeading } from "../workbench-heading";
import { signIn, signOut } from "./actions";
import { workspaceApi, type Actor, type PolicySummary } from "./session";

export default async function Workspace({ searchParams }: {
  searchParams: Promise<{ notice?: string }>;
}) {
  const { notice } = await searchParams;
  let actor: Actor | undefined;
  let unavailable = false;
  try {
    actor = await workspaceApi<Actor>("/session");
  } catch (error) {
    unavailable = !(error instanceof PolicyApiError && error.status === 401);
  }
  let policies: PolicySummary[] = [];
  if (actor) {
    try {
      policies = await workspaceApi<PolicySummary[]>("/policies");
    } catch {
      unavailable = true;
    }
  }

  return <main className="workbench">
    <WorkbenchHeading section="Restricted workspace" title="Policy workspace">
      <p>{actor ? `${actor.department} · ${actor.role}` : "Sign in with a workspace access token."}</p>
    </WorkbenchHeading>
    <div className="workbench-content">
      {unavailable && <p className="lineage-gap" role="status">The workspace is unavailable.</p>}
      {!actor ? <form action={signIn} className="policy-question">
        {notice === "signin" && <p className="lineage-gap" role="status">Sign-in failed. Check the token and try again.</p>}
        <label htmlFor="workspace-token">Workspace access token</label>
        <div>
          <input id="workspace-token" name="token" type="password" maxLength={43} autoComplete="off" required />
          <button>Sign in</button>
        </div>
      </form> : <>
        <form action={signOut} className="policy-question"><div><button>Sign out</button></div></form>
        {actor.role !== "reader" && <p><a href="/workspace/cases">Open the department case dashboard</a></p>}
        <h2>Available policies</h2>
        {!policies.length && !unavailable && <p>No policies are available to this account.</p>}
        <ul className="runs">
          {policies.map((policy) => <li key={policy.id}>
            <h3><a href={`/workspace/policies/${policy.id}`}>{policy.title}</a></h3>
            <p className="secondary">{policy.department}</p>
          </li>)}
        </ul>
      </>}
    </div>
  </main>;
}
