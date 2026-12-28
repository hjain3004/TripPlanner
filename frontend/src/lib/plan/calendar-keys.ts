/** What someone is typing in a date box, and the day it reads as so far. */
export type DayDraft = { text: string; made: string };

/** Whether a key opens the calendar. A day that was just typed keeps its spaces, and Enter then sends the form as usual. */
export function opensCalendar(key: string, draft: DayDraft | null): boolean {
  if (key === "ArrowDown") return true;
  if (key === " ") return draft === null || draft.text.trim() === "";
  return key === "Enter" && !draft?.made;
}
