"use client";

import React from "react";
import { UserGuideContent } from "@/components/UserGuideModal";

export default function UserGuidePage() {
  return (
    <div className="h-screen w-screen overflow-hidden bg-[#090d16]">
      <UserGuideContent initialTab="manual" isStandalonePage />
    </div>
  );
}
