import type { ReactNode } from "react";

export const metadata = { title: "PulseOps" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body style={{ fontFamily: "system-ui, sans-serif", margin: 0, background: "#0f172a", color: "#e2e8f0" }}>
        <header style={{ padding: "16px 24px", borderBottom: "1px solid #1e293b" }}>
          <strong>PulseOps</strong> <span style={{ opacity: 0.6 }}>Agentic AI SRE</span>
        </header>
        <main style={{ padding: 24, maxWidth: 960, margin: "0 auto" }}>{children}</main>
      </body>
    </html>
  );
}
