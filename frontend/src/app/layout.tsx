import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "SIH26037 | Autonomous Road Path-Planning Coordination Agent",
  description: "Group 23 — Multi-Agent Autonomous Mobility Simulation, LangGraph + MCP + RAG",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="bg-slate-950 text-slate-100 antialiased selection:bg-sky-500/30">
        {children}
      </body>
    </html>
  );
}
