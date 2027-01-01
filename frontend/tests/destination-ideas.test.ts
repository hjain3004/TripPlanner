import { describe, expect, it } from "vitest";
import { parsePlanJobStatus } from "@/lib/api/schemas";

describe("places offered for a trip that named none", () => {
  it("reads them with the question", () => {
    const job = parsePlanJobStatus({
      job_id: "j1",
      status: "needs_clarification",
      unresolved: ["Where would you like to go? These places fit what you asked for: Hoi An, Vietnam; Galle, Sri Lanka."],
      destination_ideas: [
        { code: "G1580541", name: "Hoi An, Vietnam", why: "Warm and calm in March." },
        { code: "G1246294", name: "Galle, Sri Lanka", why: "" },
      ],
    });
    expect(job.destination_ideas?.map((idea) => idea.name)).toEqual(["Hoi An, Vietnam", "Galle, Sri Lanka"]);
  });
  it("still reads a question with no places", () => {
    const job = parsePlanJobStatus({ job_id: "j2", status: "needs_clarification", unresolved: ["missing end date"] });
    expect(job.destination_ideas ?? []).toEqual([]);
  });
});
