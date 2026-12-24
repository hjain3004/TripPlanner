"use client";

import Link from "next/link";
import { PreferenceGroupCard } from "./preference-group-card";
import type { ProfilePreferenceGroup, ProfilePreferencesHandlers } from "./types";

interface ProfilePreferencesProps extends ProfilePreferencesHandlers {
  groups: readonly ProfilePreferenceGroup[];
}

/** The saved groups. The page above owns the heading that names them. */
export function ProfilePreferences({ groups, onSave, onReset, onRemove }: ProfilePreferencesProps) {
  if (groups.length === 0) {
    return (
      <section className="max-w-[640px]">
        <h2 className="text-h2 font-semibold tracking-[-0.02em] text-text">No saved preferences yet</h2>
        <p className="mt-2 text-[17px] leading-[1.6] text-text-muted">
          Answer a few questions during your next trip and you can save the choices that should follow you.
        </p>
      </section>
    );
  }
  return (
    <>
      <div className="grid items-start gap-6 lg:grid-cols-2">
        {groups.map((group) => (
          <PreferenceGroupCard key={group.id} group={group} onSave={onSave} onReset={onReset} onRemove={onRemove} />
        ))}
      </div>
      <p className="mt-10 max-w-[68ch] text-[15px] leading-[1.6] text-text-muted">
        A <b className="font-semibold text-text">saved preference</b> fills in future trips. An answer marked{" "}
        <b className="font-semibold text-text">this trip only</b> never changes your profile. Cards and points are kept in{" "}
        <Link href="/wallet" className="font-semibold text-primary underline underline-offset-4">your wallet</Link>.
      </p>
    </>
  );
}

export type { PreferenceDraft, ProfilePreferenceGroup, ProfilePreferencesHandlers } from "./types";
