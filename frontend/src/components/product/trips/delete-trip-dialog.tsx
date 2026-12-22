"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { failureFrom } from "@/lib/api/failure";
import { useDeleteTrip } from "@/lib/trips/use-trips";

/** Asks once, then deletes for good. A trip already gone counts as deleted. */
export function DeleteTripDialog({ tripId, name, versions, onDeleted }: {
  tripId: string;
  name: string;
  versions: number;
  onDeleted: () => void;
}) {
  const [open, setOpen] = useState(false);
  // One id per time the question is asked, so pressing the button again repeats the same request.
  const [eventId, setEventId] = useState("");
  const remove = useDeleteTrip();
  const failure = remove.isError ? failureFrom(remove.error) : null;

  return (
    <Dialog open={open} onOpenChange={(next) => {
      if (remove.isPending) return;
      if (next) { setEventId(crypto.randomUUID()); remove.reset(); }
      setOpen(next);
    }}>
      <DialogTrigger asChild>
        <Button variant="outline" className="min-h-11 px-4" aria-label={`Delete ${name}`}>Delete</Button>
      </DialogTrigger>
      <DialogContent showCloseButton={false} className="rounded-none bg-surface p-6 sm:max-w-md">
        <DialogTitle className="text-[20px] font-semibold text-text">Delete this trip?</DialogTitle>
        <DialogDescription className="text-[15px] text-text">
          {name} will be deleted with {versions === 1 ? "its saved plan" : `all ${versions} of its saved versions`} and the answers it was planned from. This can&rsquo;t be undone.
        </DialogDescription>
        {failure ? <p role="alert" className="border-2 border-warning bg-accent-2 px-4 py-3 text-[14px]">The trip was not deleted. {failure.message}</p> : null}
        <div className="mt-2 flex flex-wrap gap-4">
          <Button
            variant="destructive"
            className="min-h-11 px-5"
            disabled={remove.isPending}
            onClick={() => remove.mutate({ tripId, clientEventId: eventId }, {
              onSuccess: () => { setOpen(false); onDeleted(); },
              onError: (error) => { if (failureFrom(error).status === 404) { setOpen(false); onDeleted(); } },
            })}
          >
            {remove.isPending ? "Deleting…" : "Delete trip"}
          </Button>
          <Button variant="outline" className="min-h-11 px-5" disabled={remove.isPending} onClick={() => setOpen(false)}>Keep it</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
