"use server";

import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import { SLUG, WORKSPACE_COOKIE, workspaceApi } from "./session";

const secureCookie = process.env.VERCEL === "1" || process.env.CHITRAGUPT_SECURE_COOKIE === "1";

export async function signIn(form: FormData) {
  const token = form.get("token");
  if (typeof token !== "string" || !/^[A-Za-z0-9_-]{43}$/.test(token)) redirect("/workspace?notice=signin");
  try {
    await workspaceApi("/session", {}, token);
  } catch {
    redirect("/workspace?notice=signin");
  }
  (await cookies()).set(WORKSPACE_COOKIE, token, {
    httpOnly: true, secure: secureCookie,
    sameSite: "strict", path: "/workspace", maxAge: 8 * 60 * 60,
  });
  redirect("/workspace");
}

export async function signOut() {
  (await cookies()).set(WORKSPACE_COOKIE, "", {
    secure: secureCookie, path: "/workspace", maxAge: 0,
  });
  redirect("/workspace");
}

export async function changePolicy(form: FormData) {
  const id = form.get("policy");
  if (typeof id !== "string" || !SLUG.test(id)) notFound();
  const policy = `/policies/${id}`;
  const destination = `/workspace${policy}`;
  const intent = form.get("intent");
  try {
    if (intent === "comment") {
      const body = form.get("body");
      if (typeof body !== "string" || !body.trim() || body.length > 1000) throw new Error("Invalid comment.");
      await workspaceApi(`${policy}/comments`, { method: "POST", body: JSON.stringify({ body }) });
    } else if (intent === "grant" || intent === "revoke") {
      const recipient = form.get("recipient");
      if (typeof recipient !== "string" || !SLUG.test(recipient)) throw new Error("Invalid recipient.");
      await workspaceApi(`${policy}/grants/${recipient}`, { method: intent === "grant" ? "PUT" : "DELETE" });
    } else {
      throw new Error("Invalid workspace action.");
    }
  } catch {
    redirect(`${destination}?notice=unavailable`);
  }
  redirect(destination);
}
