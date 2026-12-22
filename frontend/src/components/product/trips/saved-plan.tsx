"use client";

import { Component, type ReactNode } from "react";
import { ResultsView } from "@/components/product/results-view";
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

export function SavedPlan({ version, afterPayments }: { version: RevisionOut; afterPayments?: ReactNode }) {
  if (!readablePlan(version.report)) return <Notice testId="version-unreadable"><p>{UNREADABLE}</p></Notice>;
  return (
    <PlanBoundary key={version.revision}>
      <ResultsView report={version.report as unknown as FinalReport} readOnly embedded afterPayments={afterPayments} />
    </PlanBoundary>
  );
}
