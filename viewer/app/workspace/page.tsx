import { ArrowRight, LockKeyhole } from "lucide-react";
import Link from "next/link";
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
  if (!actor) {
    return <main className="workspace-access">
      <div className="workspace-access-intro">
        <LockKeyhole size={24} aria-hidden="true" />
        <h1>Workspace sign-in</h1>
        <p>Sign in to open private policies and assigned reviews.</p>
      </div>
      <form action={signIn} className="policy-question">
        {unavailable && <p className="lineage-gap" role="status">The workspace is unavailable. Try again later.</p>}
        {notice === "signin" && <p className="lineage-gap" role="alert">Sign-in failed. Check your access code and try again.</p>}
        <label htmlFor="workspace-token">Access code</label>
        <input id="workspace-token" name="token" type="password" maxLength={43} autoComplete="off"
          aria-describedby="access-code-help" required />
        <p id="access-code-help" className="secondary">Use the code from your workspace administrator.</p>
        <button>Sign in <ArrowRight size={16} aria-hidden="true" /></button>
      </form>
      <Link href="/documents">Browse public documents</Link>
    </main>;
  }

  let policies: PolicySummary[] = [];
  try {
    policies = await workspaceApi<PolicySummary[]>("/policies");
  } catch {
    unavailable = true;
  }

  return <main className="workbench">
    <WorkbenchHeading section="Restricted workspace" title="Policy workspace">
      <p>{actor.department} · {actor.role}</p>
    </WorkbenchHeading>
    <div className="workbench-content">
      {unavailable && <p className="lineage-gap" role="status">The workspace is unavailable.</p>}
      <div className="workspace-actions">
        {actor.role !== "reader" && <Link className="button button-outline" href="/workspace/cases">
          Review cases <ArrowRight size={16} aria-hidden="true" />
        </Link>}
        <form action={signOut}><button className="button button-outline">Sign out</button></form>
      </div>
      <h2>Available policies</h2>
      {!policies.length && !unavailable && <p>No policies are available to this account.</p>}
      <ul className="runs">
        {policies.map((policy) => <li key={policy.id}>
          <h3><a href={`/workspace/policies/${policy.id}`}>{policy.title}</a></h3>
          <p className="secondary">{policy.department}</p>
        </li>)}
      </ul>
    </div>
  </main>;
}
