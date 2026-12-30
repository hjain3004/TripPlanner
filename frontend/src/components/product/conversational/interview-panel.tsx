"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Stepper } from "@/components/ui/stepper";
import { arriveAt } from "@/lib/ui/arrive";
import { payloadForValue } from "./answer-payload";
import { type AnswerValue, type InterviewQuestion } from "./conversational-types";
import { QuestionProgress } from "./question-progress";
import { TypedAnswerControl } from "./typed-answer-control";

interface InterviewPanelProps {
  question: InterviewQuestion;
  value?: AnswerValue;
  onChange: (value: AnswerValue) => void;
  onContinue: () => void;
  onBack?: () => void;
  onSkip?: () => void;
  onReview: () => void;
  canContinue?: boolean;
  canGoBack?: boolean;
  isSubmitting?: boolean;
  error?: string;
  announcement?: string;
  assistance?: ReactNode;
  continueLabel?: string;
  actionsDisabled?: boolean;
  controlsDisabled?: boolean;
}

export function InterviewPanel({
  question,
  value = question.answer?.value ?? null,
  onChange,
  onContinue,
  onBack,
  onSkip,
  onReview,
  canContinue = false,
  canGoBack = Boolean(onBack),
  isSubmitting = false,
  error,
  announcement,
  assistance,
  continueLabel,
  actionsDisabled = false,
  controlsDisabled = false,
}: InterviewPanelProps) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const headingId = `question-heading-${question.id}`;
  const descriptionId = `question-description-${question.id}`;

  useEffect(() => {
    arriveAt(headingRef.current);
  }, [question.id]);

  return (
    <section aria-labelledby={headingId}>
      <QuestionProgress current={question.step} total={question.totalSteps} />

      <h1 ref={headingRef} id={headingId} tabIndex={-1} className="mt-9 max-w-[22ch] font-display display-hero text-h1 leading-[1.08] text-balance text-text outline-none">
        {question.title}
      </h1>
      {question.description ? <p id={descriptionId} className="mt-3 max-w-[56ch] text-[16px] leading-[1.6] text-text-muted">{question.description}</p> : null}

      {question.profileDerived ? (
        <p className="mt-5 rounded-lg bg-accent-2 px-4 py-3 text-[15px] text-text" data-testid="profile-derived-note">
          <span className="font-semibold">From your preferences.</span> {question.profileDerived}
        </p>
      ) : null}
      {question.tripOnly ? <p className="mt-3 text-[14px] text-text-muted">This choice applies to this trip only</p> : null}

      <div className="mt-8 space-y-8">
        <TypedAnswerControl
          control={question.control}
          value={question.id === "stay_preferences" && value && typeof value === "object" && !Array.isArray(value) ? String(value.location_price_tradeoff ?? "") : value}
          onChange={question.id === "stay_preferences" ? (next) => {
            const prior = value && typeof value === "object" && !Array.isArray(value) ? value : undefined;
            onChange(payloadForValue("stay_preferences", next, prior as Parameters<typeof payloadForValue>[2]) as AnswerValue);
          } : onChange}
          disabled={isSubmitting || controlsDisabled}
          label={question.title}
          describedBy={question.description ? descriptionId : undefined}
        />

        {question.id === "stay_preferences" ? <div className="space-y-2">
          <Stepper id="stay-room-count" label="Rooms" min={1} max={10} value={value && typeof value === "object" && !Array.isArray(value) && typeof value.room_count === "number" ? value.room_count : 1} disabled={isSubmitting || controlsDisabled} onChange={(roomCount) => {
            const base = value && typeof value === "object" && !Array.isArray(value) ? value : payloadForValue("stay_preferences", value);
            onChange({ ...base, room_count: roomCount ?? 1 } as AnswerValue);
          }} />
          <p className="text-sm text-text-muted">Sample hotel prices cover one room. Availability and capacity need checking; extra rooms may cost more.</p>
        </div> : null}
        {assistance}
      </div>

      <div className="mt-4 min-h-6" aria-live="polite" aria-atomic="true">
        {announcement ? <p className="text-[14px] text-text-muted">{announcement}</p> : null}
        {error ? <p className="text-[15px] font-medium text-danger" role="alert">{error}</p> : null}
      </div>

      <div className="mt-6 flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap gap-1 max-sm:justify-between sm:gap-2">
          <Button type="button" variant="outline" size="lg" onClick={onBack} disabled={!canGoBack || isSubmitting || actionsDisabled} aria-label="Go back to the previous question">
            Back
          </Button>
          {question.canSkip && onSkip ? (
            <Button type="button" variant="ghost" size="lg" className="max-sm:px-3" onClick={onSkip} disabled={isSubmitting || actionsDisabled}>
              No preference
            </Button>
          ) : null}
          <Button type="button" variant="ghost" size="lg" className="max-sm:px-3" onClick={onReview} disabled={isSubmitting || actionsDisabled}>
            Review answers
          </Button>
        </div>
        <Button type="button" size="lg" onClick={onContinue} disabled={!canContinue || isSubmitting || actionsDisabled}>
          {isSubmitting ? "Saving…" : continueLabel ?? (question.step === question.totalSteps ? "Check your trip" : "Continue")}
        </Button>
      </div>
      <p className="mt-9 border-t border-border pt-5 text-[14px] text-text-muted">Your answers are saved as you go. You can come back to them on any device.</p>
    </section>
  );
}
