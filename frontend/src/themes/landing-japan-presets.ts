/**
 * Landing-only visual presets for TripWise · The Japan arrival (Phases 1 & 2).
 * Lives in src/themes/ so literal palette hex values remain scoped to the theme layer
 * and never leak into shared product tokens or /plan routes.
 */

export interface LandingTuningConfig {
  /** Total forward glide duration in seconds (Find Japan + Across Scale + Fuji Arrival). */
  durationSec: number;
  /** Deceleration curve power k >= 2 (higher = softer, longer deceleration into rest). */
  decelPower: number;
  /** Initial takeoff softness factor (0.1 = crisp start, 0.8 = slower initial acceleration). */
  accelSoftness: number;
  /** Primary action & selected destination mark accent hex. */
  accentColor: string;
  /** Ocean / sky backdrop color hex inside the scene. */
  skyColor: string;
  /** Model landmass warm sand color hex. */
  sandColor: string;
  /** Warm off-white page ground hex. */
  pageColor: string;
  /** Cloud white card stock hex. */
  cloudColor: string;
  /** Daylight warmth 0 (cool crisp daylight) .. 1 (warm golden morning). */
  lightWarmth: number;
}

export const OPTION_A_PRESET: LandingTuningConfig = {
  durationSec: 4.85,
  decelPower: 3.25,
  accelSoftness: 0.34,
  accentColor: "#A83E32",
  skyColor: "#B9D8E8",
  sandColor: "#DFCEB5",
  pageColor: "#F6F2EA",
  cloudColor: "#FFFDFA",
  lightWarmth: 0.62,
};

export const LANDING_PALETTE_PRESETS: ReadonlyArray<{
  id: string;
  label: string;
  accentColor: string;
  skyColor: string;
  sandColor: string;
}> = [
  {
    id: "option-a",
    label: "A · Lacquer Red (Recommended)",
    accentColor: "#A83E32",
    skyColor: "#B9D8E8",
    sandColor: "#DFCEB5",
  },
  {
    id: "option-b",
    label: "B · Harbor Blue",
    accentColor: "#275D78",
    skyColor: "#B9D8E8",
    sandColor: "#DFCEB5",
  },
  {
    id: "option-c",
    label: "C · Iris Ink",
    accentColor: "#62477E",
    skyColor: "#B9D8E8",
    sandColor: "#DFCEB5",
  },
];

export const LANDING_SCENE_COLORS = {
  ink: "#263437",
  inkSoft: "#4B5D61",
  japanReliefTint: "#E7D8C1",
  japanCoastInk: "#3D4C50",
  graticuleInk: "#6F94A8",
  coolDaylight: "#F2F7FF",
  warmMorningLight: "#FFE0B5",
  warmFillLight: "#FFF2DF",
  cloudHalo: "#FFFDFA",
  // Phase 2 Fuji Lakeshore matte architectural-model palette
  skyZenith: "#9FC6DC",
  skyHorizon: "#F3EFE6",
  seamVeil: "#F4F0E8",
  fujiSlopeBase: "#6A8295",
  fujiSlopeMid: "#849CAE",
  fujiSnow: "#FFFDFA",
  fujiSnowShadow: "#D1DFE9",
  ridgeFar: "#B8C2BC",
  ridgeMid: "#C9C0AF",
  lakeShallow: "#B9D8E8",
  lakeDeep: "#95BAD0",
  lakeSkyReflect: "#E4EFF4",
  lakeShoreShadow: "#87A6B9",
  shoreStone: "#D6C5AC",
  shorePlatform: "#E5D8C3",
  canopyRoof: "#EFE6D8",
  canopySoffit: "#C9B69C",
  canopyTimber: "#9C7B5C",
  canopyHardware: "#3B4346",
  branchBark: "#3B312F",
  branchCalyx: "#6D4645",
  blossomChalkA: "#FFFDFA",
  blossomChalkB: "#FBF1EC",
  blossomChalkC: "#F5E2DC",
  blossomBudA: "#E7B4AD",
  blossomBudB: "#F0CCC5",
  blossomCenter: "#C99474",
} as const;
