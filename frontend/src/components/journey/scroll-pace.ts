/** Changes how much scrolling a part of a camera move takes. `by` is in screens: above zero is slower, below zero faster. */
export type Stretch = { from: number; to: number; by: number };

const soft = (x: number) => {
  const t = Math.min(1, Math.max(0, x));
  return t * t * (3 - 2 * t);
};

/** The speed eases in and out of every stretch, so nothing jerks. Lengths and positions are in screens. */
export function pace(length: number, stretches: readonly Stretch[]) {
  const scrolled = (at: number) => stretches.reduce((sum, { from, to, by }) => sum + by * soft((at - from) / (to - from)), at);
  return {
    length: scrolled(length),
    /** Where the move is, in its own screens, after this much scrolling. */
    at(screens: number): number {
      let low = 0, high = length;
      for (let i = 0; i < 40; i++) {
        const middle = (low + high) / 2;
        if (scrolled(middle) < screens) low = middle;
        else high = middle;
      }
      return (low + high) / 2;
    },
  };
}
