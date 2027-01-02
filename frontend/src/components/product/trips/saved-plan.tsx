"use client";

import { Component, type ReactNode } from "react";
import { PlanBody } from "@/components/product/plan/plan-body";
import { Notice } from "@/components/product/trips/trips-problem";
import type { FinalReport, RevisionOut } from "@/lib/api";
import { readablePlan } from "@/lib/trips/readable-plan";
import { useChecklist } from "@/lib/trips/use-checklist";

const UNREADABLE = "This version was saved by an earlier Cardinerary and can’t be shown any more. It has not been changed or lost: other versions of this trip may still open.";

/** A stored plan is returned exactly as it was saved, so an old one may not fit today's screen. */
class PlanBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  override render() {
    return this.state.failed ? <Notice testId="version-unreadable"><p>{UNREADABLE}</p></Notice> : this.props.children;
  }
}

/** The plan with its own ticks. They are notes beside it, so the plan itself stays as it was saved. */
function PlanWithTicks({ tripId, version }: { tripId: string; version: RevisionOut }) {
  return <PlanBody report={version.report as unknown as FinalReport} savedTicks={useChecklist(tripId, version.revision)} />;
}

/** A saved version, to read: only the checklist ticks can be changed. */
export function SavedPlan({ tripId, version }: { tripId: string; version: RevisionOut }) {
  if (!readablePlan(version.report)) return <Notice testId="version-unreadable"><p>{UNREADABLE}</p></Notice>;
  return (
    <PlanBoundary key={version.revision}>
      <div data-testid="saved-plan" className="space-y-16"><PlanWithTicks tripId={tripId} version={version} /></div>
    </PlanBoundary>
  );
}
