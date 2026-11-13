import type { ReactNode } from "react";
import "@fontsource-variable/bricolage-grotesque";
import "@fontsource-variable/dm-sans";
import { AppNavigation } from "./app-navigation";
import "./styles.css";
import "./home.css";

export const metadata = {
  title: "ChitraguptAI | Policy research",
  description: "Find evidence in higher-education policy, trace amendments, and review affected documents.",
};

export default function Layout({ children }: { children: ReactNode }) {
  return <html lang="en"><body>
    <a className="skip-link" href="#main-content">Skip to content</a>
    <AppNavigation />
    <div id="main-content" tabIndex={-1}>{children}</div>
  </body></html>;
}
