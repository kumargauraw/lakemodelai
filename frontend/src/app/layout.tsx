import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "LakeModel AI — Databricks Medallion Data Modeling Studio",
  description:
    "AI-Native Databricks Unity Catalog & Medallion Architecture Data Modeling SaaS replacing Erwin Data Modeler.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="antialiased selection:bg-indigo-500/30 selection:text-indigo-100">
        {children}
      </body>
    </html>
  );
}
