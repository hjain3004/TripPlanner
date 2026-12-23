/** The licence line for the drawn city views, and the one promise every page shares. */
export function SiteFooter() {
  return (
    <footer className="border-t border-border bg-surface text-[13px] text-text-muted">
      <div className="mx-auto flex w-full max-w-[1240px] flex-wrap items-center justify-between gap-x-8 gap-y-1 px-5 py-4 sm:px-8">
        <p>TripPlanner never books, pays or moves points for you.</p>
        <p>
          City views drawn with OpenMapTiles and Mapterhorn, from data ©{" "}
          <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer" className="py-3 underline underline-offset-4 transition-colors hover:text-text">OpenStreetMap contributors</a>
        </p>
      </div>
    </footer>
  );
}
