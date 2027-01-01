import { describe, expect, it } from "vitest";

import { parsePlanJobStatus } from "@/lib/api/schemas";
import { waitingLine } from "@/components/product/plan/plan-progress";

describe("a plan waiting for a free slot", () => {
  it("reads its place in line from the job status", () => {
    const job = parsePlanJobStatus({ job_id: "j1", status: "queued", queue_position: 3 });
    expect(job.queue_position).toBe(3);
  });

  it("says where it is in line, and nothing about a line when there is none", () => {
    expect(waitingLine(null)).toBe("Waiting to start");
    expect(waitingLine(1)).toBe("Many trips are being planned right now. Yours starts next.");
    expect(waitingLine(4)).toBe("Many trips are being planned right now. Yours is number 4 in line.");
  });
});
