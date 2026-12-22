import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "CODEFORGE X — Autonomous Software Engineering",
  description: "Graph-Guided Repository Intelligence, Groq Patch Orchestration & Verified Draft PRs",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen antialiased selection:bg-emerald-500/30">{children}</body>
    </html>
  );
}
