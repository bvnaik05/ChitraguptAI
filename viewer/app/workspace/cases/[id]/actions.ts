"use server";

import { notFound, redirect } from "next/navigation";
import { PolicyApiError } from "../../../intake-api";
import { workspaceApi } from "../../session";
import { CASE_ID } from "../case";

export async function decideCase(form: FormData) {
  const id = form.get("case");
  if (typeof id !== "string" || !CASE_ID.test(id)) notFound();
  const path = `/cases/${id}`;
  const destination = `/workspace${path}`;
  const disposition = form.get("disposition");
  const rationale = form.get("rationale");
  if ((disposition !== "accepted" && disposition !== "dismissed")
      || typeof rationale !== "string" || !rationale.trim() || rationale.length > 500) {
    redirect(`${destination}?notice=invalid`);
  }
  try {
    await workspaceApi(`${path}/resolution`, { method: "POST", body: JSON.stringify({ disposition, rationale }) });
  } catch (error) {
    const notice = error instanceof PolicyApiError && error.status === 409 ? "resolved" : "unavailable";
    redirect(`${destination}?notice=${notice}`);
  }
  redirect(destination);
}
