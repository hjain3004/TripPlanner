import type { ActionProposalOut, FinalReport } from "@/lib/api";
import { failureFrom } from "@/lib/api/failure";
import { formatDay } from "@/lib/plan/dates";
import type { PlanAsk } from "@/lib/plan/plan-chat-workspace";

/** What came back for a request: a change to approve, a question to settle, or an answer. */
export type ChatReply =
  | { kind: "change"; proposalId: string; title: string; details: string[]; apply: string }
  | { kind: "question"; question: string; choices: { id: string; label: string; ask: PlanAsk | null }[] }
  | { kind: "answer"; text: string; price: { minor: number; currency: string } | null }
  | { kind: "nothing"; text: string };

type Edit =
  | { op: "remove_item"; poi_id: string; day_index: number }
  | { op: "add_item"; poi_id: string; day_index: number; position: number }
  | { op: "move_item"; poi_id: string; from_day_index: number; to_day_index: number; position: number }
  | { op: "replace_item"; old_poi_id: string; new_poi_id: string; day_index: number }
  | { op: "reorder_day"; day_index: number; poi_ids: string[] };

const daysOf = (report: FinalReport) => report.itinerary?.days ?? [];
const dayName = (report: FinalReport, index: number) => {
  const date = daysOf(report)[index]?.date;
  return date ? `day ${index + 1} (${formatDay(date)})` : `day ${index + 1}`;
};
function stopName(report: FinalReport, id: string): string | null {
  for (const day of daysOf(report)) for (const item of day.items ?? []) if (item.poi_id === id) return item.name || null;
  return null;
}
const stopsOn = (report: FinalReport, dates: string[]) =>
  daysOf(report).filter((day) => dates.includes(day.date)).flatMap((day) => (day.items ?? []).map((item) => item.name).filter((name): name is string => Boolean(name)));
const list = (names: string[]) => new Intl.ListFormat("en-GB", { type: "conjunction" }).format(names);
const strings = (value: unknown): string[] => (Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : []);

/** Requests this plan is sure to understand, made from its own stops. */
export function chatExamples(report: FinalReport): string[] {
  const days = daysOf(report);
  const count = new Map<string, number>();
  for (const day of days) for (const item of day.items ?? []) if (item.name) count.set(item.name, (count.get(item.name) ?? 0) + 1);
  const examples: string[] = [];
  const busy = days.findIndex((day) => (day.items ?? []).some((item) => item.name && count.get(item.name) === 1));
  const stop = days[busy]?.items?.find((item) => item.name && count.get(item.name) === 1)?.name;
  if (stop) {
    examples.push(`Remove ${stop}`);
    const other = days.findIndex((_, index) => index !== busy);
    if (other >= 0) examples.push(`Move ${stop} to day ${other + 1}`);
  }
  examples.push(`Make day ${Math.min(days.length, 2) || 1} more relaxed`, "Make the trip more relaxed");
  return examples;
}

/** A choice the server offered, as the exact change it stands for. `null` when it needs more words. */
export function askForChoice(report: FinalReport, asked: string, choiceId: string): PlanAsk | null {
  const parts = /^(remove|add|move):(.+):(\d+)$/.exec(choiceId);
  if (!parts) return null;
  const [, verb, poiId, at] = parts;
  const day = Number(at);
  const edit = (value: Edit): PlanAsk => ({ action: { kind: "deterministic_edit", edit: value } });
  if (verb === "remove") return edit({ op: "remove_item", poi_id: poiId!, day_index: day });
  if (verb === "add") return edit({ op: "add_item", poi_id: poiId!, day_index: day, position: daysOf(report)[day]?.items?.length ?? 0 });
  const target = Number(/\bto day (\d{1,2})\b/i.exec(asked)?.[1] ?? 0) - 1;
  if (!daysOf(report)[target]) return null;
  const stops = daysOf(report)[target]?.items?.length ?? 0;
  return edit({ op: "move_item", poi_id: poiId!, from_day_index: day, to_day_index: target, position: target === day ? Math.max(stops - 1, 0) : stops });
}

const REPRICED = "The budget and card advice are worked out again. Your flights and hotel stay the same.";

function editText(report: FinalReport, edit: Edit): string {
  const name = (id: string) => stopName(report, id);
  switch (edit.op) {
    case "remove_item": return `Remove ${name(edit.poi_id) ?? "a stop"} from ${dayName(report, edit.day_index)}`;
    case "add_item": return `Add ${name(edit.poi_id) ?? "the place you asked for"} to ${dayName(report, edit.day_index)}`;
    case "move_item": return edit.from_day_index === edit.to_day_index
      ? `Move ${name(edit.poi_id) ?? "a stop"} within ${dayName(report, edit.to_day_index)}`
      : `Move ${name(edit.poi_id) ?? "a stop"} from ${dayName(report, edit.from_day_index)} to ${dayName(report, edit.to_day_index)}`;
    case "replace_item": return `Replace ${name(edit.old_poi_id) ?? "a stop"} on ${dayName(report, edit.day_index)} with ${name(edit.new_poi_id) ?? "the place you asked for"}`;
    case "reorder_day": return `Put ${dayName(report, edit.day_index)} in this order: ${list(edit.poi_ids.map((id) => name(id) ?? "a stop"))}`;
  }
}

/** Reads the preference values a patch carries, by field name. */
function patched(action: Record<string, unknown>): Record<string, unknown> {
  const entries = (action.patch as { entries?: { payload?: Record<string, unknown> }[] } | null | undefined)?.entries ?? [];
  return Object.assign({}, ...entries.map((entry) => entry.payload ?? {})) as Record<string, unknown>;
}

/** The server answers this kind of request by dropping stops, never by choosing other ones. */
function onlySlowsDown(action: Record<string, unknown>): boolean {
  const entries = (action.patch as { entries?: { question_id?: string }[] } | null | undefined)?.entries ?? [];
  return typeof action.day_theme !== "string" && patched(action).pace === "relaxed" && entries.every((entry) => entry.question_id === "daily_rhythm");
}

function replanTitle(report: FinalReport, action: Record<string, unknown>, dates: string[]): string {
  const where = action.scope === "trip" ? "the whole trip" : list(dates.map((date) => dayName(report, daysOf(report).findIndex((day) => day.date === date))));
  if (typeof action.day_theme === "string") return `Plan ${where} again around ${action.day_theme}`;
  const values = patched(action);
  if (Array.isArray(values.interests)) return `Plan ${where} again around ${list(strings(values.interests))}`;
  if (values.pace === "relaxed") return `Plan ${where} again at a slower pace`;
  if (values.pace === "packed") return `Plan ${where} again with more in each day`;
  return `Plan ${where} again`;
}

function searchDetails(report: FinalReport, values: Record<string, unknown>, nameOf: (code: string) => string): string[] {
  const now = report.trip_spec;
  const lines: string[] = [];
  if (values.destination && values.destination !== now?.destination_city) lines.push(`Destination: ${nameOf(now?.destination_city ?? "")} becomes ${nameOf(String(values.destination))}.`);
  if (typeof values.start_date === "string" && typeof values.end_date === "string" && (values.start_date !== now?.start_date || values.end_date !== now?.end_date)) lines.push(`Dates: ${formatDay(now?.start_date)} to ${formatDay(now?.end_date, true)} becomes ${formatDay(values.start_date)} to ${formatDay(values.end_date, true)}. Every day is planned again.`);
  if (typeof values.travelers === "number" && values.travelers !== now?.travelers) lines.push(`Travelers: ${now?.travelers} becomes ${values.travelers}.`);
  if (typeof values.cabin === "string") lines.push(`Cabin: ${values.cabin.replaceAll("_", " ")}.`);
  if (typeof values.room_count === "number") lines.push(`Rooms: ${values.room_count}.`);
  return lines;
}

/** Puts the server's typed proposal in plain words. Only what the server decided is described. */
export function readProposal(report: FinalReport, asked: string, proposal: ActionProposalOut, nameOf: (code: string) => string = (code) => code): ChatReply {
  const { action, impact } = proposal;
  const change = (title: string, details: string[], apply = "Apply"): ChatReply => ({ kind: "change", proposalId: proposal.proposal_id, title, details, apply });
  if (action.kind === "clarification_required") {
    const choices = (action.choices ?? []) as { id: string; label: string }[];
    return { kind: "question", question: String(action.question), choices: choices.map(({ id, label }) => ({ id, label: label.replace(/\d{4}-\d{2}-\d{2}/g, (day) => formatDay(day)), ask: askForChoice(report, asked, id) })) };
  }
  if (action.kind === "explanation_request") return explain(report, action);
  if (action.kind === "profile_update_proposal") return change("Remember this for your future trips", ["This plan stays as it is."], "Remember it");
  if (impact.changes_trip === false) return { kind: "nothing", text: "Your plan already matches that, so there is nothing to change." };
  if (action.kind === "deterministic_edit") return change(editText(report, action.edit as Edit), [REPRICED]);
  if (action.kind === "scoped_itinerary_replan") {
    const dates = strings(impact.affected_dates);
    const stops = stopsOn(report, dates);
    return change(replanTitle(report, action, dates), [
      ...(onlySlowsDown(action)
        ? [...(stops.length > 0 ? [`Some of these stops may be dropped: ${list(stops)}.`] : []), "No new stops are added."]
        : [...(stops.length > 0 ? [`These stops may be swapped or dropped: ${list(stops)}.`] : []), "We pick the new stops when you apply, so you can’t see them first."]),
      ...(dates.length < daysOf(report).length ? ["Other days stay as they are."] : []),
      REPRICED,
    ]);
  }
  if (action.kind === "provider_invalidating_change") {
    const searched = strings(impact.refetch_domains);
    return change("Change the trip details", [
      ...searchDetails(report, patched(action), nameOf),
      searched.length > 0 ? `We look up ${list(searched.map((item) => (item === "flight" ? "flights" : "hotels")))} again, so prices can change. Any ${list(searched)} you chose yourself is dropped.` : "Your flights and hotel stay the same.",
      "The budget and card advice are worked out again.",
    ]);
  }
  if (action.kind === "wallet_or_objective_change") {
    return change(action.adopt_current_wallet ? "Use the cards and points in your wallet now" : "Change what the card advice aims for", [
      ...(typeof action.objective === "string" ? [`New aim: ${action.objective.replaceAll("_", " ")}.`] : []),
      ...(typeof action.points_priority === "string" ? [`Points: ${action.points_priority.replaceAll("_", " ")}.`] : []),
      "The days, flights and hotel stay the same. The budget and card advice are worked out again.",
    ]);
  }
  return { kind: "nothing", text: "That can’t be changed here. Your plan stays as it is." };
}

function explain(report: FinalReport, action: Record<string, unknown>): ChatReply {
  const id = String(action.target_id);
  const line = action.target_kind === "cost_line" ? report.costed_trip?.lines?.find((item) => item.id === id) : undefined;
  if (line) return { kind: "answer", text: `${line.label} is in your budget at`, price: { minor: line.amount_minor, currency: line.currency } };
  const day = daysOf(report).findIndex((item) => (item.items ?? []).some((stop) => stop.poi_id === id));
  const stop = daysOf(report)[day]?.items?.find((item) => item.poi_id === id);
  if (stop) return { kind: "answer", text: `${stop.name ?? "That stop"} is on ${dayName(report, day)}.`, price: null };
  return { kind: "nothing", text: "The reasons we have are in the plan below, next to each item." };
}

export type ChatProblem = { message: string; way: "examples" | "sign-in" | "reload" | "again" | null };

/** What a refused or lost request means. `applying`: the visitor had pressed Apply. */
export function chatProblem(error: unknown, applying = false): ChatProblem {
  const { code, message, status } = failureFrom(error);
  if (code.startsWith("INTERPRETATION_")) return { message: "I didn’t understand that, so nothing was changed. Try one of these:", way: "examples" };
  if (status === 401) return { message: "Your sign-in has expired, so nothing was changed. Sign in again and come back to this plan.", way: "sign-in" };
  if (status === null) return { message: applying ? "We lost the connection and don’t know if the change was made. Try again: it won’t be made twice." : "We lost the connection, so nothing was changed. Try again.", way: "again" };
  if (["STALE_WORKSPACE", "PROPOSAL_NOT_PENDING", "PROPOSAL_NOT_FOUND"].includes(code)) return { message: "This plan was changed somewhere else, such as another tab. Load the latest version, then ask again.", way: "reload" };
  if (code === "OPERATION_IN_PROGRESS") return { message: "Another change to this plan is still being made. Wait a moment and try again.", way: "again" };
  if (code === "WORKSPACE_REBUILD_REQUIRED") return { message: "This plan was made by an older version of the site, so it can’t be changed this way. Make it again to get a fresh one.", way: null };
  if (code === "PLAN_RESULT_UNAVAILABLE" || status === 404 || status === 410) return { message: "This plan is no longer here, so it can’t be changed. Make it again to get a fresh one.", way: null };
  if (code === "STALE_WALLET") return { message: "Your wallet changed since you asked, so nothing was changed. Ask again.", way: null };
  if (code === "POST_PLAN_QUOTA_EXCEEDED") return { message: "This plan has had as many requests in words as it can take. Requests worded like these may still work:", way: "examples" };
  if (code === "RATE_LIMITED" || status === 429) return { message: "Too many requests just now, so nothing was changed. Wait a minute and try again.", way: "again" };
  if (code === "UNSAFE_INPUT") return { message: "Please leave out card and account numbers. Nothing was changed.", way: null };
  if (code === "INPUT_TOO_LARGE") return { message: "That is too long. Ask for one change at a time.", way: null };
  if (code === "REFINEMENT_LIMIT_REACHED") return { message: "This trip has used all its changes, so nothing was changed. Make a new plan to change it again.", way: null };
  if (code === "INVALID_ACTION") return { message: "That change does not fit your current plan, so nothing was changed.", way: "examples" };
  return status >= 500
    ? { message: "Changing the plan isn’t working right now. Try again in a moment.", way: "again" }
    : { message: `Nothing was changed. ${message}`, way: null };
}
