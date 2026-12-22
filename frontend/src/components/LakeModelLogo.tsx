"use client";

import React, { useId } from "react";

interface LakeModelLogoProps {
  className?: string;
  /** Optional variant: "default" (indigo/sky) or "portal" (emerald/sky for published business portal) */
  variant?: "default" | "portal";
}

/**
 * LakeModel AI custom brand mark — "ER Graph Constellation"
 * Geometric hexagon enclosing 3 connected ER entity nodes with PK/FK edges and a 4-point AI spark.
 * Platform-neutral across Databricks, Snowflake, BigQuery, Apache Iceberg, and PostgreSQL.
 */
export function LakeModelLogo({ className = "h-8 w-8", variant = "default" }: LakeModelLogoProps) {
  const uid = useId().replace(/:/g, "");
  const bgId = `lm-bg-${uid}`;
  const borderId = `lm-border-${uid}`;
  const hexId = `lm-hex-${uid}`;
  const hubId = `lm-hub-${uid}`;
  const sparkId = `lm-spark-${uid}`;

  const isPortal = variant === "portal";

  return (
    <svg
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-label="LakeModel AI logo"
      role="img"
    >
      <defs>
        <linearGradient id={bgId} x1="4" y1="4" x2="60" y2="60" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={isPortal ? "#064e3b" : "#1e1b4b"} />
          <stop offset="52%" stopColor="#0f172a" />
          <stop offset="100%" stopColor={isPortal ? "#0c4a6e" : "#082f49"} />
        </linearGradient>
        <linearGradient id={borderId} x1="2" y1="2" x2="62" y2="62" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={isPortal ? "#34d399" : "#818cf8"} stopOpacity="0.85" />
          <stop offset="100%" stopColor="#38bdf8" stopOpacity="0.7" />
        </linearGradient>
        <linearGradient id={hexId} x1="12" y1="12" x2="52" y2="54" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={isPortal ? "#34d399" : "#a5b4fc"} />
          <stop offset="55%" stopColor={isPortal ? "#10b981" : "#6366f1"} />
          <stop offset="100%" stopColor="#38bdf8" />
        </linearGradient>
        <linearGradient id={hubId} x1="35" y1="28" x2="49" y2="40" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor={isPortal ? "#10b981" : "#6366f1"} />
          <stop offset="100%" stopColor="#0ea5e9" />
        </linearGradient>
        <linearGradient id={sparkId} x1="43" y1="9" x2="55" y2="23" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#f0f9ff" />
          <stop offset="100%" stopColor="#38bdf8" />
        </linearGradient>
      </defs>

      {/* Rounded squircle badge */}
      <rect x="2" y="2" width="60" height="60" rx="15" fill={`url(#${bgId})`} />
      <rect x="2.75" y="2.75" width="58.5" height="58.5" rx="14.25" stroke={`url(#${borderId})`} strokeWidth="1.5" />

      {/* Open geometric hexagon frame (leaving top-right space for the AI spark) */}
      <path
        d="M40.5 16.6 L32 11.8 L13.8 22.3 L13.8 43.3 L32 53.8 L50.2 43.3 L50.2 29.2"
        stroke={`url(#${hexId})`}
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />

      {/* PK/FK relationship connectors between the 3 ER entity nodes */}
      <path
        d="M23 30.2 L23 37.8"
        stroke={isPortal ? "#34d399" : "#818cf8"}
        strokeOpacity="0.7"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <path
        d="M29.2 25.5 L35.2 31.4"
        stroke={isPortal ? "#6ee7b7" : "#a5b4fc"}
        strokeWidth="2.2"
        strokeLinecap="round"
      />
      <path
        d="M29.2 42.3 L35.2 36.4"
        stroke="#7dd3fc"
        strokeWidth="2.2"
        strokeLinecap="round"
      />

      {/* Top-Left ER Entity Node */}
      <rect
        x="17.2"
        y="21.2"
        width="11.8"
        height="8.8"
        rx="2.6"
        fill="#0f172a"
        stroke={isPortal ? "#34d399" : "#818cf8"}
        strokeWidth="2"
      />
      <line x1="20.2" y1="25.6" x2="26" y2="25.6" stroke={isPortal ? "#a7f3d0" : "#c7d2fe"} strokeWidth="1.8" strokeLinecap="round" />

      {/* Bottom-Left ER Entity Node */}
      <rect
        x="17.2"
        y="37.8"
        width="11.8"
        height="8.8"
        rx="2.6"
        fill="#0f172a"
        stroke="#38bdf8"
        strokeWidth="2"
      />
      <line x1="20.2" y1="42.2" x2="26" y2="42.2" stroke="#bae6fd" strokeWidth="1.8" strokeLinecap="round" />

      {/* Right-Center Hub Entity Node (Unified Multi-Platform Model) */}
      <rect
        x="35.2"
        y="28.3"
        width="13.4"
        height="11.2"
        rx="3"
        fill={`url(#${hubId})`}
        stroke="#e0f2fe"
        strokeWidth="1.4"
      />
      <line x1="38.5" y1="32.2" x2="45.3" y2="32.2" stroke="#ffffff" strokeWidth="1.8" strokeLinecap="round" />
      <line x1="38.5" y1="35.8" x2="43.4" y2="35.8" stroke="#e0f2fe" strokeOpacity="0.85" strokeWidth="1.6" strokeLinecap="round" />

      {/* Subtle 4-point AI Spark at top-right */}
      <path
        d="M49 9.8 C49.5 13.7 51.3 15.5 55.2 16 C51.3 16.5 49.5 18.3 49 22.2 C48.5 18.3 46.7 16.5 42.8 16 C46.7 15.5 48.5 13.7 49 9.8 Z"
        fill={`url(#${sparkId})`}
      />
    </svg>
  );
}
