import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "LakeModel AI — Multi-Platform Agentic Data Modeler",
  description:
    "Open-source AI-native ER & Medallion data modeling studio for Databricks, Snowflake, BigQuery, Apache Iceberg & PostgreSQL — with a 16-tool governed MCP server.",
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
