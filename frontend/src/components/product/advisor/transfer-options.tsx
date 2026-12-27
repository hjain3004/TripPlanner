import { CardChip } from "@/components/product/card-face";
import { PointsRoute } from "@/components/product/points-route";
import { count, Unverified } from "@/components/product/advisor/advisor-parts";
import type { TransferAnswer } from "@/lib/advisor/answers";
import { plainNote, programName, sourceName } from "@/lib/advisor/names";
import type { PlanOptionsOut } from "@/lib/api";
import { cn } from "@/lib/utils";

/** How many of each card's points it takes, and whether the visitor has them. */
export function TransferOptions({ answer, options, unverified }: { answer: TransferAnswer; options?: PlanOptionsOut; unverified: boolean }) {
  const hotel = programName(answer.target_program_id);
  const found = answer.options.filter((option) => option.route_found);
  const missing = answer.options.filter((option) => !option.route_found);
  return (
    <div data-testid="transfer-options" className="space-y-5">
      {found.length > 0 ? <PointsRoute from={found.map((option) => ({ id: option.source_program_id, name: sourceName(option.source_program_id, options) }))} to={hotel} /> : null}
      {found.length > 0 ? (
        <ul className="divide-y divide-border">
          {found.map((option) => {
            const { source_points_needed: needed, source_points_available: available, shortfall, source_points_moved: moved, points_received: received } = option;
            const card = sourceName(option.source_program_id, options);
            return (
              <li key={option.source_program_id} className="flex gap-4 py-5 first:pt-0 last:pb-0">
                <CardChip cardId={option.source_program_id} className="mt-1" />
                <div className="min-w-0">
                  {needed != null && answer.target_points != null ? (
                    <p className="text-[20px] font-semibold leading-snug tracking-[-0.02em] text-text tabular-nums">{count(needed)} {card} points get you {count(answer.target_points)} {hotel} points</p>
                  ) : moved != null && received != null && moved > 0 ? (
                    <p className="text-[20px] font-semibold leading-snug tracking-[-0.02em] text-text tabular-nums">{count(moved)} {card} points become {count(received)} {hotel} points</p>
                  ) : (
                    <p className="text-[20px] font-semibold leading-snug tracking-[-0.02em] text-text">{card} points can move to {hotel}</p>
                  )}
                  {available == null ? <p className="mt-1 text-[16px] text-text-muted">Add your {card} points above to see if you have enough.</p>
                    : shortfall != null ? (
                      <p className={cn("mt-1 text-[16px] tabular-nums", shortfall > 0 ? "text-text" : "text-savings-text")}>
                        You have {count(available)}{shortfall > 0 ? `, so you are ${count(shortfall)} short.` : ", which is enough."}
                      </p>
                    ) : null}
                  {option.bonus_bp > 0 ? <p className="mt-1 text-[15px] text-text-muted">Includes a {option.bonus_bp / 100}% transfer bonus.</p> : null}
                  {option.note ? <p className="mt-1 text-[15px] text-text-muted">{plainNote(option.note)}</p> : null}
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}
      {missing.length > 0 ? (
        <p className="text-[16px] leading-[1.6] text-text-muted">
          We have no rate on file for moving {missing.map((option) => sourceName(option.source_program_id, options)).join(" or ")} points to {hotel}. Check with your bank.
        </p>
      ) : null}
      {answer.several_nights ? <p className="text-[16px] text-text-muted">We read the hotel points as the total for the stay. If that is the price for one night, ask again with the total.</p> : null}
      {found.length > 0 ? <p className="text-[16px] leading-[1.6] text-text">Before you move anything, check that the room can be booked with points. Moving points can&rsquo;t be undone.</p> : null}
      {unverified && found.length > 0 ? <Unverified>Check the transfer rate in your card account first.</Unverified> : null}
    </div>
  );
}
