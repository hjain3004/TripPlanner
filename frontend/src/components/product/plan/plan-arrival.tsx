"use client";

import { useEffect } from "react";
import { createPortal } from "react-dom";
import { useSearchParams } from "next/navigation";
import { CABIN_ARRIVAL, CABIN_PICTURE } from "@/components/journey/cabin/cabin-picture";
import { lastPicture, releaseLastPicture } from "@/components/journey/opening/last-picture";
import { arrivalFrom } from "@/components/journey/opening/openings";
import { useFilmCut } from "@/components/journey/use-journey-mode";
import styles from "@/themes/plan-arrival.module.css";

/**
 * `/plan?...&from=singapore-sunrise`: the film's last picture stays behind the form, so the flight seems to end in the planner.
 * Any other address gets nothing, and the page is as it always was.
 */
export function PlanArrival() {
  const from = useSearchParams().get("from"), opening = arrivalFrom(from);
  const cutName = useFilmCut();
  const picture = cutName && (from === CABIN_ARRIVAL ? CABIN_PICTURE : opening && lastPicture(opening, cutName)); // no cut yet: still on the server
  // The opening left the same picture here while this page was loading.
  useEffect(() => {
    if (!picture) return;
    const frame = requestAnimationFrame(releaseLastPicture);
    return () => cancelAnimationFrame(frame);
  }, [picture]);
  if (!picture) return null;
  const { src, objectPosition } = picture;
  return (
    <>
      <span className={styles.arrived} data-from={opening?.id ?? from} hidden />
      {/* In the body itself: the page fades in when the route changes, and the picture must not. */}
      {createPortal(
        <div className={styles.backdrop} aria-hidden="true" data-testid="plan-arrival">
          {/* eslint-disable-next-line @next/next/no-img-element -- the very file the opening has loaded already */}
          <img src={src} alt="" decoding="sync" style={{ objectPosition }} />
        </div>,
        document.body,
      )}
    </>
  );
}
