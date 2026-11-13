import Image from "next/image";
import Link from "next/link";
import { ArrowDown, ArrowRight, ArrowUpRight, Files, GitBranch, Search } from "lucide-react";
import { redirect } from "next/navigation";
import policyIllustration from "./policy-notebook.webp";

const tools = [
  {
    title: "Find the source",
    description: "Browse reviewed UGC editions and search the original regulation for a passage.",
    href: "/documents",
    action: "Browse documents",
    icon: Files,
  },
  {
    title: "Trace a change",
    description: "See which wording applied in an academic year and follow it back to the amendment.",
    href: "/lineage",
    action: "Explore lineage",
    icon: GitBranch,
  },
  {
    title: "Follow the evidence",
    description: "Ask what a change replaced and see the source passages behind the result.",
    href: "/investigate",
    action: "Start an investigation",
    icon: Search,
  },
];

export default async function Home({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const query = await searchParams;
  // Existing citation bookmarks use the home route with a version or PDF page.
  if (query.version !== undefined || query.page !== undefined) {
    const intake = new URLSearchParams();
    for (const key of ["version", "page"]) {
      const value = query[key];
      if (typeof value === "string") intake.set(key, value);
    }
    redirect(`/intake?${intake}#source`);
  }

  return <main className="home">
    <section className="home-hero" aria-labelledby="hero-title">
      <div className="hero-copy">
        <p className="hero-kicker">Higher-education policy</p>
        <h1 id="hero-title">Follow the<br /> fine print<span>.</span></h1>
        <p>Find the rule that applies, see what changed, and go straight to the original source.</p>
        <div className="hero-actions">
          <Link className="button button-yellow" href="/ask">Ask a policy question <ArrowRight size={19} aria-hidden="true" /></Link>
          <a className="button hero-scroll" href="#policy-tools">Explore the tools <ArrowDown size={17} aria-hidden="true" /></a>
        </div>
      </div>
      <div className="hero-illustration">
        <Image src={policyIllustration} alt="" preload sizes="(max-width: 720px) 85vw, 500px" />
      </div>
    </section>
    <section className="home-tools" id="policy-tools" aria-labelledby="tools-title">
      <h2 id="tools-title">What are you looking for?</h2>
      <div className="tool-grid">
        {tools.map(({ title, description, href, action, icon: Icon }) => (
          <article className="tool-card" key={href}>
            <span className="tool-icon"><Icon size={26} aria-hidden="true" /></span>
            <h3>{title}</h3>
            <p>{description}</p>
            <Link href={href}>{action} <ArrowUpRight size={17} aria-hidden="true" /></Link>
          </article>
        ))}
      </div>
    </section>
    <section className="home-case" aria-labelledby="case-title">
      <div>
        <h2 id="case-title">What changed in Regulation 3?</h2>
        <p>Compare how the reviewed UGC provisions applied across academic years.</p>
      </div>
      <Link className="button button-yellow" href="/compare">Compare provisions <ArrowRight size={19} aria-hidden="true" /></Link>
    </section>
  </main>;
}
