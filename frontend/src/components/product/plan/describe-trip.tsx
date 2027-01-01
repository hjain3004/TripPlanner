"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { failureFrom } from "@/lib/api/failure";
import { planFromWords } from "@/lib/plan/described-trip";

const MOST_LETTERS = 2000;

/** The trip in the traveler's own words: where, when, what they like, even if vague. */
export function DescribeTrip({ tone = "plain" }: { tone?: "plain" | "cover" }) {
  const router = useRouter();
  const [words, setWords] = useState("");
  const start = useMutation({ mutationFn: () => planFromWords(words.trim()), onSuccess: (address) => router.push(address) });
  const failure = start.isError ? failureFrom(start.error) : null;
  const muted = tone === "cover" ? "text-on-deep" : "text-text-muted";
  return (
    <form data-testid="describe-trip" className="space-y-3" onSubmit={(event) => { event.preventDefault(); if (words.trim() && !start.isPending) start.mutate(); }}>
      <label htmlFor="describe-trip-words" className={tone === "cover" ? "block text-[16px] font-semibold text-on-deep" : "block text-[16px] font-semibold text-text"}>Or describe your trip in your own words</label>
      <Textarea id="describe-trip-words" value={words} maxLength={MOST_LETTERS} rows={3} aria-describedby="describe-trip-help" onChange={(event) => setWords(event.target.value)} placeholder="From Pune, a week somewhere warm and quiet by the sea in March, good food, not too far" />
      <p id="describe-trip-help" className={`text-[14px] ${muted}`}>Say where you leave from. If you don&rsquo;t name a place, we suggest a few that fit.</p>
      <Button type="submit" size="lg" disabled={!words.trim() || start.isPending}>{start.isPending ? "Starting…" : "Plan this trip"}</Button>
      {failure ? <p role="alert" className="text-[15px] text-danger">{failure.message}</p> : null}
    </form>
  );
}
