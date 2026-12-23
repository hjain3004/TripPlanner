"use client";

import { Component, type ReactNode } from "react";
import { PlanBody } from "@/components/product/plan/plan-body";
import { Notice } from "@/components/product/trips/trips-problem";
import type { FinalReport, RevisionOut } from "@/lib/api";
import { readablePlan } from "@/lib/trips/readable-plan";

const UNREADABLE = "This version was saved by an earlier TripPlanner and can’t be shown any more. It has not been changed or lost: other versions of this trip may still open.";

/** A stored plan is returned exactly as it was saved, so an old one may not fit today's screen. */
class PlanBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  override render() {
    return this.state.failed ? <Notice testId="version-unreadable"><p>{UNREADABLE}</p></Notice> : this.props.children;
  }
}

/** A saved version, to read: nothing in it can be changed. */
export function SavedPlan({ version }: { version: RevisionOut }) {
  if (!readablePlan(version.report)) return <Notice testId="version-unreadable"><p>{UNREADABLE}</p></Notice>;
  return (
    <PlanBoundary key={version.revision}>
      <div data-testid="saved-plan" className="space-y-16"><PlanBody report={version.report as unknown as FinalReport} /></div>
    </PlanBoundary>
  );
}
