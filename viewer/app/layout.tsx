import type { ReactNode } from "react";
import "./styles.css";

export const metadata = { title: "ChitraguptAI | Intake review" };

export default function Layout({ children }: { children: ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
