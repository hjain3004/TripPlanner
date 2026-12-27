"use client";

import { useCallback, useEffect, useState } from "react";
import { RequireSession } from "@/components/product/auth/require-session";
import { AppFrame } from "@/components/product/app-frame";
import { PageCover } from "@/components/product/city-cover";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ProfilePreferences } from "@/components/product/profile";
import type { PreferenceDraft, ProfilePreferenceGroup } from "@/components/product/profile";
import { emptyPreferencePatch, projectTravelPreferences, buildPreferencePatch } from "@/components/product/profile/profile-projection";
import {
  getPreferencesPlanningPreferencesGet,
  patchPreferencesPlanningPreferencesPatch,
  removePreferencesPlanningPreferencesSectionDelete,
  type TravelPreferenceProfile,
} from "@/lib/api";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";

type LoadState = "loading" | "ready" | "error";
function SavedPreferences() {
  const [groups, setGroups] = useState<readonly ProfilePreferenceGroup[]>([]);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [error, setError] = useState("");

  const applyProfile = useCallback((profile: TravelPreferenceProfile) => {
    setGroups(projectTravelPreferences(profile));
    setLoadState("ready");
    setError("");
  }, []);

  const load = useCallback(async () => {
    setLoadState("loading");
    const result = await getPreferencesPlanningPreferencesGet({ client: apiClient });
    if (result.error || !result.data) throw new Error(result.response?.status === 401 ? "Your sign-in has expired. Sign in again to see your preferences." : "We could not load your saved preferences.");
    applyProfile(result.data.profile);
  }, [applyProfile]);

  useEffect(() => {
    void Promise.resolve().then(load).catch((cause: unknown) => {
      setLoadState("error");
      setError(cause instanceof Error ? cause.message : "Could not load your saved preferences.");
    });
  }, [load]);

  const save = async (groupId: string, values: PreferenceDraft): Promise<boolean> => {
    setError("");
    const result = await patchPreferencesPlanningPreferencesPatch({ client: apiClient, body: buildPreferencePatch(groupId, values, new Date().toISOString()), headers: csrfHeaders() });
    if (result.error || !result.data) {
      setError("We couldn’t save that group. Your draft is still open; try again.");
      return false;
    }
    applyProfile(result.data.profile);
    return true;
  };

  const resetGroup = async (groupId: string): Promise<boolean> => {
    setError("");
    const result = await patchPreferencesPlanningPreferencesPatch({
      client: apiClient,
      body: emptyPreferencePatch(groupId),
      headers: csrfHeaders(),
    });
    if (result.error || !result.data) {
      setError("We couldn’t update that preference group. Nothing was changed.");
      return false;
    }
    applyProfile(result.data.profile);
    return true;
  };

  const removeGroup = async (groupId: string): Promise<boolean> => {
    setError("");
    const result = await removePreferencesPlanningPreferencesSectionDelete({
      client: apiClient,
      path: { section: groupId as "flight" | "stay" | "rhythm" | "experiences" | "constraints" | "optimization" },
      headers: csrfHeaders(),
    });
    if (result.error || !result.data) {
      setError("We couldn’t update that preference group. Nothing was changed.");
      return false;
    }
    applyProfile(result.data.profile);
    return true;
  };

  return (
    <>
        {loadState === "loading" ? <div role="status" aria-label="Loading your saved preferences" className="grid gap-6 lg:grid-cols-2"><Skeleton className="h-80 w-full" /><Skeleton className="h-80 w-full" /></div> : null}
        {loadState === "error" ? <div className="rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px]" role="alert"><p>{error}</p><Button type="button" variant="outline" className="mt-4" onClick={() => void load().catch((cause: unknown) => setError(cause instanceof Error ? cause.message : "Could not load your saved preferences."))}>Try again</Button></div> : null}
        {loadState === "ready" ? <>
          {error ? <p className="mb-6 rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px] text-text" role="alert">{error}</p> : null}
          <ProfilePreferences groups={groups} onSave={save} onReset={resetGroup} onRemove={removeGroup} />
        </> : null}
    </>
  );
}

export default function ProfilePage() {
  return (
    <AppFrame cover={<PageCover plain="fuji" title="Your travel memory" intro="The choices saved here fill in your next trip. You can always answer differently for one journey." />}>
      <RequireSession next="/profile" reason="Your travel preferences are saved to your account and fill in future trips.">
        <SavedPreferences />
      </RequireSession>
    </AppFrame>
  );
}
