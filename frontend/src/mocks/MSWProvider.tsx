"use client";

import { useEffect } from "react";
import { MOCK_MODE } from "@/lib/api/client-config";

export function MSWProvider({ children }: { children: React.ReactNode }) {
  useEffect(() => {
    if (MOCK_MODE) void import("./start").then(({ startMocks }) => startMocks());
  }, []);

  return <>{children}</>;
}
