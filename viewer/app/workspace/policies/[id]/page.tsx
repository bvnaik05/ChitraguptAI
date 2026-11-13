import { notFound, redirect } from "next/navigation";
import { PolicyApiError } from "../../../intake-api";
import { WorkbenchHeading } from "../../../workbench-heading";
import { changePolicy } from "../../actions";
import { SLUG, workspaceApi, type PolicySummary } from "../../session";

type Policy = PolicySummary & {
  body: string;
  comments: { id: number; actor_id: string; body: string; created_at: string }[];
  grants: { actor_id: string }[];
};

export default async function PolicyDetail({ params, searchParams }: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ notice?: string }>;
}) {
  const [{ id }, { notice }] = await Promise.all([params, searchParams]);
  if (!SLUG.test(id)) notFound();
  let policy: Policy;
  try {
    policy = await workspaceApi<Policy>(`/policies/${id}`);
  } catch (error) {
    if (error instanceof PolicyApiError && error.status === 401) redirect("/workspace");
    if (error instanceof PolicyApiError && error.status === 404) notFound();
    return <main>
      <WorkbenchHeading title="Policy workspace" />
      <p className="lineage-gap" role="status">The workspace is unavailable.</p>
    </main>;
  }

  return <main className="workbench">
    <WorkbenchHeading section="Restricted workspace" title={policy.title}>
      <p>{policy.department}</p>
    </WorkbenchHeading>
    <div className="workspace">
      <section aria-label="Policy and access">
        <h2>Working policy</h2>
        <p>{policy.body}</p>
        {policy.can_manage && <>
          <h2>Share access</h2>
          <form action={changePolicy} className="policy-question">
            <input type="hidden" name="policy" value={id} />
            <input type="hidden" name="intent" value="grant" />
            <label htmlFor="recipient">Recipient account ID</label>
            <div><input id="recipient" name="recipient" maxLength={80} required /><button>Grant access</button></div>
          </form>
          <ul className="runs">
            {policy.grants.map((grant) => <li key={grant.actor_id}>
              <form action={changePolicy} className="policy-question inline-action">
                <input type="hidden" name="policy" value={id} />
                <input type="hidden" name="recipient" value={grant.actor_id} />
                <input type="hidden" name="intent" value="revoke" />
                <div><span>{grant.actor_id}</span><button>Revoke access</button></div>
              </form>
            </li>)}
          </ul>
        </>}
      </section>
      <section aria-label="Policy discussion">
        <h2>Discussion</h2>
        {notice === "unavailable" && <p className="lineage-gap" role="status">The change could not be saved.</p>}
        <form action={changePolicy} className="policy-question">
          <input type="hidden" name="policy" value={id} />
          <input type="hidden" name="intent" value="comment" />
          <label htmlFor="comment">Add a comment</label>
          <textarea id="comment" name="body" maxLength={1000} rows={3} required />
          <div><button>Post comment</button></div>
        </form>
        {!policy.comments.length && <p>No comments yet.</p>}
        <ul className="runs">
          {policy.comments.map((comment) => <li key={comment.id}>
            <p className="secondary">{comment.actor_id} · <time dateTime={comment.created_at}>{comment.created_at.slice(0, 10)}</time></p>
            <p className="discussion-comment">{comment.body}</p>
          </li>)}
        </ul>
      </section>
    </div>
  </main>;
}
