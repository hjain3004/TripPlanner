import type { PictureFile } from "../picture-film";
import type { FilmCutName } from "../shot-film";
import { FILM_SIZES } from "../singapore/sg-film";

/** One encoding of a film, with the still that stands in for it. The still is the film's first picture. */
export type OpeningCut = {
  film: PictureFile;
  poster: string;
  /** Replaces the opening's own `focus`, for a cut that is already cropped around it. */
  focus?: number;
};

/** Everything that differs between two destinations. A new one needs its film files and an entry in `OPENINGS`. */
export type Opening = {
  id: string;
  place: string;
  /** Shown under the name on the globe. */
  sub: string;
  /** What the film shows, for people who cannot see it. */
  alt: string;
  lat: number;
  lon: number;
  /** `light` and `portrait` are optional: without them phones and slow connections get `full`. */
  cuts: { full: OpeningCut } & Partial<Record<FilmCutName, OpeningCut>>;
  /** Screen heights of scrolling for the film. More is slower. */
  screens: number;
  /** The part of the picture tall windows keep, 0 (left) to 1 (right). */
  focus: number;
  end: { title: string; text: string; action: string; href: string };
};

/** The files `scripts/import-film.mjs` writes for a destination. */
export function importedCuts(id: string): Record<FilmCutName, OpeningCut> {
  const cut = (name: FilmCutName): OpeningCut => ({
    film: { src: `/journey/${id}/film-${name}.bin`, name: "TWFILM2" },
    poster: `/journey/${id}/poster-${name}.webp`,
  });
  return { full: cut("full"), light: cut("light"), portrait: { ...cut("portrait"), focus: 0.5 } };
}

export const OPENINGS: readonly Opening[] = [
  {
    id: "singapore",
    place: "Singapore",
    sub: "Marina Bay and the Supertrees",
    alt: "Marina Bay in early sun, then a flight over the water to the raised walkway between the Supertrees at Gardens by the Bay.",
    lat: 1.283,
    lon: 103.86,
    // The film made for /journey/singapore, which does not list its own pictures.
    cuts: {
      full: {
        film: { src: "/journey/singapore/film.bin", name: "TWFILM1", unlisted: { first: "/journey/singapore/start.webp", sizes: FILM_SIZES } },
        poster: "/journey/singapore/start.webp",
      },
    },
    screens: 9,
    focus: 0.5,
    end: {
      title: "Plan Singapore with your own cards",
      text: "Add your dates and the cards you hold. The planner works out the budget and which card to use for each booking.",
      action: "Plan my trip",
      href: "/plan",
    },
  },
];
