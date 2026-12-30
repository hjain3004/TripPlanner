import localFont from "next/font/local";

const manrope = localFont({
  src: "../../../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});
const poiret = localFont({
  src: "../../../fonts/poiret-one-regular.woff2",
  weight: "400",
  variable: "--font-poiret-one",
  display: "swap",
});

/** The letters of the plane cabin, on the first page and over the cities. */
export const DAY_FONTS = `${manrope.variable} ${poiret.variable}`;
