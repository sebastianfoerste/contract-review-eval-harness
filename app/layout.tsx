import type { Metadata } from "next";
import type { ReactNode } from "react";

import { ViewerBanner } from "./viewer-banner";
import "./globals.css";

export const metadata: Metadata = {
  title: "Contract review bench",
  description:
    "Score an AI contract review against answer sets decided by a lawyer for three synthetic contracts. Not legal advice.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <a className="skip" href="#main">Skip to content</a>
        <div className="frame">
          <header className="mast">
            <a className="brand" href="/">
              <p className="eyebrow">Synthetic contracts · not legal advice</p>
              <strong>Contract review bench</strong>
            </a>
            <nav className="nav" aria-label="Bench">
              <a href="/">Score</a>
              <a href="/history">History</a>
            </nav>
          </header>
          <ViewerBanner />
          <main id="main">{children}</main>
          <footer>
            <p>
              The bench scores with the harness scorer, unchanged. Answer sets stay the ones a lawyer decided, shipped with the three bundled cases.
              A pilot-eligible result supports a supervised pilot at most. A lawyer still confirms every flag and citation.
            </p>
          </footer>
        </div>
      </body>
    </html>
  );
}
