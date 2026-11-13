"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ArrowUpRight, BookOpen, Menu, SlidersHorizontal } from "lucide-react";

const links = [
  { href: "/ask", label: "Ask" },
  { href: "/documents", label: "Documents" },
  { href: "/lineage", label: "Lineage" },
  { href: "/compare", label: "Compare" },
  { href: "/investigate", label: "Investigate" },
  { href: "/intake", label: "Intake" },
];

export function AppNavigation() {
  const pathname = usePathname();
  const inWorkspace = pathname.startsWith("/workspace");

  return <>
    <header className="app-header">
      <div className="nav-inner">
        <Link className="brand" href="/" aria-current={pathname === "/" ? "page" : undefined}>
          <span className="brand-mark"><BookOpen size={18} aria-hidden="true" /></span>
          Chitragupt<span className="brand-ai">AI</span>
        </Link>
        <nav className="desktop-nav" aria-label="Policy tools">
          <ToolLinks pathname={pathname} />
        </nav>
        <Link className="workspace-link button button-outline" href="/workspace"
          aria-current={inWorkspace ? "page" : undefined}>
          Workspace <ArrowUpRight size={15} aria-hidden="true" />
        </Link>
        <details className="mobile-nav" key={pathname}>
          <summary className="button button-outline"><Menu size={18} aria-hidden="true" /> Menu</summary>
          <nav aria-label="Policy tools">
            <ToolLinks pathname={pathname} />
            <Link href="/workspace" aria-current={inWorkspace ? "page" : undefined}>Workspace</Link>
          </nav>
        </details>
      </div>
    </header>
    {pathname !== "/" && <details className="view-options">
      <summary className="button button-outline">
        <SlidersHorizontal size={16} aria-hidden="true" /> View
      </summary>
      <label><input id="compact-view" type="checkbox" /> Compact spacing</label>
    </details>}
  </>;
}

function ToolLinks({ pathname }: { pathname: string }) {
  return links.map(({ href, label }) => (
    <Link key={href} href={href} aria-current={
      pathname === href ? "page" : pathname.startsWith(href + "/") ? "location" : undefined
    }>{label}</Link>
  ));
}
