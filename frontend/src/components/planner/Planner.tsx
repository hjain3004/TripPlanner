"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import Link from "next/link";
import { DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { ArrowLeft, GripVertical, MapPin, Plus, Search, Trash2, X } from "lucide-react";
import { SAMPLE_LABEL, StopTicket } from "@/components/landing/ticket/StopTicket";
import { cardLabel, channelLabel, formatMinor, formatPoints } from "@/components/landing/ticket/format";
import { getJapanTicket, type JapanTicket } from "@/lib/japan-sample";
import { LAKE_DAY, SNOW_FROM, SUGGESTIONS, addedItem, city, loadTrip, type PlannerItem, type Suggestion } from "./trip-data";
import type { MapColors } from "./map-style";
import type { PlannerMap } from "./planner-map";
import styles from "./planner.module.css";

const trip = loadTrip();
const tickets: Record<string, JapanTicket> = Object.fromEntries(
  trip.report.japan_sample.stops.map(stop => [stop.itinerary_poi_id, getJapanTicket(trip.report, stop.stop_id)]),
);
const currency = trip.report.japan_sample.currency;
const totals = trip.report.optimizer_result;

const weekday = new Intl.DateTimeFormat("en-GB", { weekday: "short", timeZone: "UTC" });
const longDay = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
const at = (date: string) => new Date(`${date}T00:00:00Z`);

type Order = Record<string, string[]>;

/** A Wanderlog-style workspace for the sample Japan trip: days, an editable itinerary and one linked map. */
export function Planner() {
  const [items, setItems] = useState<Record<string, PlannerItem>>(trip.items);
  const [order, setOrder] = useState<Order>(() => Object.fromEntries(trip.days.map(day => [day.date, day.itemIds])));
  const [activeDay, setActiveDay] = useState(trip.days[0]?.date ?? "");
  const [selected, setSelected] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [tab, setTab] = useState<"days" | "cards">("days");
  const [adding, setAdding] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const [mapState, setMapState] = useState<"loading" | "ready" | "failed">("loading");

  const pageRef = useRef<HTMLDivElement>(null);
  const hostRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<PlannerMap | null>(null);
  /** Only the guest's own scrolling steers the map, never the list moving to something they clicked. */
  const byHand = useRef(false);

  const guide = useCallback((target: Element | null, block: ScrollLogicalPosition) => {
    byHand.current = false;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    target?.scrollIntoView({ block, behavior: calm ? "instant" : "smooth" });
  }, []);

  const openDay = useCallback((date: string, scroll: boolean) => {
    setActiveDay(date);
    if (scroll) setSelected(null); // an open ticket stays open while the guest reads on
    const day = trip.days.find(entry => entry.date === date);
    if (day) mapRef.current?.fly(day.camera);
    if (scroll) guide(listRef.current?.querySelector(`[data-day="${date}"]`) ?? null, "start");
  }, [guide]);

  const dayOf = useCallback((id: string) => Object.keys(order).find(date => order[date]?.includes(id)) ?? null, [order]);

  const select = useCallback((id: string, fromMap: boolean) => {
    const item = items[id];
    if (!item) return;
    const date = dayOf(id);
    if (date) setActiveDay(date);
    setTab("days");
    setSelected(id);
    mapRef.current?.fly(item.camera);
    // The ticket opens inside the row, so wait for it before bringing the row into view.
    window.setTimeout(() => guide(listRef.current?.querySelector(`[data-item="${id}"]`) ?? null, fromMap ? "center" : "nearest"), 60);
  }, [dayOf, guide, items]);

  const selectRef = useRef(select);
  useEffect(() => { selectRef.current = select; }, [select]);

  useEffect(() => {
    const host = hostRef.current, page = pageRef.current, first = trip.days[0];
    if (!host || !page || !first) return;
    const stop = new AbortController();
    const css = getComputedStyle(page);
    const color = (name: string) => css.getPropertyValue(name).trim();
    const colors: MapColors = {
      route: color("--pl-route"), routeCasing: color("--pl-route-casing"), low: color("--pl-low"), green: color("--pl-green"),
      high: color("--pl-high"), rock: color("--pl-rock"), snow: color("--pl-snow"), wood: color("--pl-wood"), park: color("--pl-park"),
      sea: color("--pl-sea"), water: color("--pl-water"), road: color("--pl-road"), roadMain: color("--pl-road-main"),
      roadEdge: color("--pl-road-edge"), rail: color("--pl-rail"), building: color("--pl-building"), buildingTall: color("--pl-building-tall"),
      border: color("--pl-border"), label: color("--pl-label"), labelWater: color("--pl-label-water"), halo: color("--pl-halo"),
      shade: color("--pl-shade"), light: color("--pl-light"), sky: color("--pl-sky"), horizon: color("--pl-horizon"),
    };
    // Development only: ?look=lat,lon opens the same map anywhere, to judge it on places with no artwork.
    const look = process.env.NODE_ENV === "development" ? new URLSearchParams(window.location.search).get("look")?.split(",").map(Number) : undefined;
    const [lat, lon] = look ?? [];
    const elsewhere = lat !== undefined && lon !== undefined && Number.isFinite(lat) && Number.isFinite(lon) ? city(lon, lat) : null;
    void import("./planner-map")
      .then(({ PlannerMap: Workspace }) => Workspace.create(host, elsewhere ?? first.camera, colors, {
        onSelect: id => selectRef.current(id, true), onHover: setHovered,
      }, window.matchMedia("(prefers-reduced-motion: reduce)").matches, elsewhere ? null : SNOW_FROM, stop.signal))
      .then(map => {
        if (!map || stop.signal.aborted) return;
        mapRef.current = map;
        setMapState("ready");
      })
      .catch(error => {
        if (stop.signal.aborted) return;
        console.warn(`[planner] map unavailable (${error instanceof Error ? error.message : "error"})`);
        setMapState("failed");
      });
    return () => { stop.abort(); mapRef.current = null; };
  }, []);

  useEffect(() => {
    if (mapState !== "ready") return;
    const dayIds = order[activeDay] ?? [];
    mapRef.current?.show({
      items: Object.values(order).flat().flatMap(id => (items[id] ? [items[id]] : [])),
      numbers: Object.fromEntries(dayIds.map((id, index) => [id, index + 1])),
      dayIds, selected,
    });
  }, [activeDay, items, mapState, order, selected]);

  useEffect(() => { mapRef.current?.hover(hovered); }, [hovered]);

  /** Reading down the itinerary flies the map from day to day. */
  const onScroll = () => {
    const list = listRef.current;
    if (!list || !byHand.current) return;
    const line = list.getBoundingClientRect().top + list.clientHeight * 0.38;
    const sections = Array.from(list.querySelectorAll<HTMLElement>("[data-day]"));
    const end = list.scrollTop + list.clientHeight >= list.scrollHeight - 4;
    const current = end ? sections.at(-1) : sections.filter(section => section.getBoundingClientRect().top <= line).at(-1);
    const date = current?.dataset.day;
    if (date && date !== activeDay) openDay(date, false);
  };

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (!over || active.id === over.id) return;
    const id = String(active.id), target = String(over.id);
    const from = dayOf(id), to = dayOf(target);
    const item = items[id];
    if (!from || !to || !item) return;
    if (from !== to && item.origin === "sample") {
      setMessage(`${item.name} belongs to ${longDay.format(at(from))} in this sample, so it stays on that day.`);
      return;
    }
    setOrder(previous => {
      const source = previous[from] ?? [], destination = previous[to] ?? [];
      if (from === to) return { ...previous, [from]: arrayMove(source, source.indexOf(id), source.indexOf(target)) };
      const next = [...destination];
      next.splice(destination.indexOf(target), 0, id);
      return { ...previous, [from]: source.filter(entry => entry !== id), [to]: next };
    });
    setActiveDay(to);
    setMessage("Moved. Card advice is unchanged.");
  };

  const add = (date: string, place: Suggestion) => {
    const item = addedItem(place);
    setItems(previous => ({ ...previous, [item.id]: item }));
    setOrder(previous => ({ ...previous, [date]: [...(previous[date] ?? []), item.id] }));
    setAdding(null);
    setActiveDay(date);
    setSelected(item.id);
    setMessage(`${place.name} added. No price is included for it.`);
    mapRef.current?.fly(item.camera);
    window.setTimeout(() => guide(listRef.current?.querySelector(`[data-item="${item.id}"]`) ?? null, "center"), 80);
  };

  /** `?place=chureito` arrives from the globe with that place already on the lake day. */
  const arrive = useRef(add);
  useEffect(() => { arrive.current = add; });
  const arrived = useRef(false);
  useEffect(() => {
    if (mapState === "loading" || arrived.current) return;
    arrived.current = true;
    const wanted = new URLSearchParams(window.location.search).get("place");
    const place = SUGGESTIONS.find(entry => entry.id === wanted);
    if (place) arrive.current(LAKE_DAY, place);
  }, [mapState]);

  const remove = (id: string) => {
    const name = items[id]?.name ?? "Place";
    setOrder(previous => Object.fromEntries(Object.entries(previous).map(([date, ids]) => [date, ids.filter(entry => entry !== id)])));
    setSelected(null);
    setMessage(`${name} removed.`);
  };

  const used = useMemo(() => new Set(Object.values(order).flat()), [order]);
  const listed = (date: string) => (order[date] ?? []).flatMap(id => (items[id] ? [items[id]] : []));

  return (
    <div ref={pageRef} className={styles.page}>
      <nav className={styles.rail} aria-label="Days">
        <Link href="/journey?room3d=1" className={styles.home} aria-label="Back to the globe"><ArrowLeft size={20} aria-hidden="true" /></Link>
        {trip.days.map(day => (
          <button
            key={day.date} type="button" className={styles.dayTab} aria-current={activeDay === day.date ? "date" : undefined}
            aria-label={`${longDay.format(at(day.date))}, ${day.title}`}
            onClick={() => { setTab("days"); window.setTimeout(() => openDay(day.date, true), 0); }}
          >
            <span>{weekday.format(at(day.date))}</span>
            <strong>{day.date.slice(-2)}</strong>
          </button>
        ))}
      </nav>

      <section className={styles.column} aria-label="Trip">
        <div ref={listRef} className={styles.list} onScroll={tab === "days" ? onScroll : undefined}
          onWheel={() => { byHand.current = true; }} onTouchMove={() => { byHand.current = true; }}
          onPointerDown={event => { if (event.target === event.currentTarget) byHand.current = true; }}
          onKeyDown={event => { if (/^(Arrow|Page|Home|End)/.test(event.key)) byHand.current = true; }}
        >
          <header className={styles.cover}>
            {/* eslint-disable-next-line @next/next/no-img-element -- local still from the landing flight */}
            <img src="/journey/shot/aerial-1440.webp" alt="" />
            <div>
              <h1>Japan</h1>
              <p>Sample trip. 20 to 24 December 2026. Two people, from Delhi.</p>
            </div>
          </header>

          <dl className={styles.money}>
            <div><dt>Pay now</dt><dd>{formatMinor(totals.cash_outlay_now_minor, currency)}</dd></div>
            <div><dt>Back in points, est.</dt><dd>{formatMinor(totals.rewards_value_minor, currency)}</dd></div>
          </dl>

          <div className={styles.tabs} role="tablist" aria-label="Trip views">
            <button type="button" role="tab" aria-selected={tab === "days"} onClick={() => setTab("days")}>Itinerary</button>
            <button type="button" role="tab" aria-selected={tab === "cards"} onClick={() => {
              setTab("cards");
              const list = listRef.current, tabs = list?.querySelector<HTMLElement>("[role=tablist]");
              if (list && tabs) list.scrollTop = Math.min(list.scrollTop, (tabs.previousElementSibling as HTMLElement).offsetTop);
            }}>Which card to use</button>
          </div>

          {tab === "days" ? (
            <DndContext id="trip-days" sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
              {trip.days.map(day => (
                <section key={day.date} data-day={day.date} className={styles.day} aria-label={longDay.format(at(day.date))}>
                  <h2><span>{day.title}</span><small>{longDay.format(at(day.date))}</small></h2>
                  <SortableContext items={order[day.date] ?? []} strategy={verticalListSortingStrategy}>
                    <ol>
                      {listed(day.date).map((item, index) => (
                        <Row
                          key={item.id} item={item} number={index + 1} ticket={tickets[item.id]}
                          open={selected === item.id} lit={hovered === item.id} note={notes[item.id] ?? ""}
                          onToggle={() => {
                            if (selected !== item.id) return select(item.id, false);
                            setSelected(null);
                            openDay(day.date, false);
                          }}
                          onHover={on => setHovered(on ? item.id : null)}
                          onNote={text => setNotes(previous => ({ ...previous, [item.id]: text }))}
                          onRemove={item.origin === "added" ? () => remove(item.id) : undefined}
                        />
                      ))}
                    </ol>
                  </SortableContext>
                  {adding === day.date ? (
                    <AddPlace used={used} lakeFirst={day.title.includes("Lake")} onAdd={place => add(day.date, place)} onClose={() => setAdding(null)} />
                  ) : (
                    <button type="button" className={styles.add} onClick={() => setAdding(day.date)}><Plus size={17} aria-hidden="true" />Add a place</button>
                  )}
                </section>
              ))}
            </DndContext>
          ) : (
            <CardPlan onOpen={id => select(id, true)} />
          )}

          <p className={styles.fine}>
            {SAMPLE_LABEL}. Map positions are example areas, not booked venues. Changes last until you close this page.
          </p>
        </div>
        <p className={styles.message} role="status" data-on={message !== ""} onAnimationEnd={() => setMessage("")} key={message}>{message}</p>
      </section>

      <div className={styles.mapWrap}>
        <div className={styles.poster} data-gone={mapState !== "loading"} aria-hidden="true" />
        <div ref={hostRef} className={styles.map} data-ready={mapState === "ready"} role="region" aria-label="Trip map" />
        {mapState === "failed" ? <p className={styles.mapNote}>The map could not load. The itinerary still works. Check your connection and refresh.</p> : null}
      </div>
    </div>
  );
}

type RowProps = {
  item: PlannerItem; number: number; ticket: JapanTicket | undefined; open: boolean; lit: boolean; note: string;
  onToggle: () => void; onHover: (on: boolean) => void; onNote: (text: string) => void; onRemove: (() => void) | undefined;
};

function Row({ item, number, ticket, open, lit, note, onToggle, onHover, onNote, onRemove }: RowProps) {
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({ id: item.id, disabled: item.fixed });
  const style: CSSProperties = { transform: CSS.Translate.toString(transform), transition };
  const pay = ticket?.stop.payment_state;
  return (
    <li
      ref={setNodeRef} style={style} data-item={item.id} className={styles.row}
      data-open={open} data-lit={lit} data-dragging={isDragging}
      onPointerEnter={() => onHover(true)} onPointerLeave={() => onHover(false)}
    >
      <div className={styles.head}>
        <button type="button" className={styles.main} aria-expanded={open} onClick={onToggle}>
          <span className={styles.picture} style={item.image ? { backgroundImage: `url("${item.image}")` } : undefined}>{item.image ? null : <MapPin size={26} aria-hidden="true" />}<b>{number}</b></span>
          <span className={styles.text}>
            <strong>{item.name}</strong>
            <span>{item.area}</span>
            <span className={styles.pay} data-kind={pay ?? "none"}>
              {pay === "payable" && ticket?.assignment
                ? <><b>{formatMinor(ticket.assignment.line.amount_minor, currency)}</b> on {cardLabel(ticket.assignment.card_id)}</>
                : pay === "included" ? "Paid with the outbound flight" : pay === "free" ? "Free" : "No price added"}
            </span>
          </span>
        </button>
        {item.fixed ? null : (
          <button ref={setActivatorNodeRef} type="button" className={styles.grip} aria-label={`Move ${item.name}`} {...attributes} {...listeners}>
            <GripVertical size={18} aria-hidden="true" />
          </button>
        )}
      </div>
      {open ? (
        <div className={styles.detail}>
          {ticket ? <StopTicket poiId={item.id} /> : <p>Check opening hours and tickets before you go. TripWise has no price for this place yet.</p>}
          <label>
            <span>Notes</span>
            <textarea value={note} rows={2} placeholder="Reservation number, what to order, who is meeting you" onChange={event => onNote(event.target.value)} />
          </label>
          {onRemove ? <button type="button" className={styles.remove} onClick={onRemove}><Trash2 size={15} aria-hidden="true" />Remove from trip</button> : null}
        </div>
      ) : null}
    </li>
  );
}

function AddPlace({ used, lakeFirst, onAdd, onClose }: { used: Set<string>; lakeFirst: boolean; onAdd: (place: Suggestion) => void; onClose: () => void }) {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const found = SUGGESTIONS
    .filter(place => !used.has(`added-${place.id}`) && `${place.name} ${place.area}`.toLowerCase().includes(q))
    .toSorted((a, b) => (lakeFirst ? a.lon - b.lon : 0))
    .slice(0, 5);
  return (
    <div className={styles.search} onKeyDown={event => { if (event.key === "Escape") onClose(); }}>
      <div>
        <Search size={17} aria-hidden="true" />
        <input autoFocus value={query} onChange={event => setQuery(event.target.value)} placeholder="Search places" aria-label="Search places" />
        <button type="button" onClick={onClose} aria-label="Close search"><X size={17} aria-hidden="true" /></button>
      </div>
      <ul>
        {found.map(place => (
          <li key={place.id}><button type="button" onClick={() => onAdd(place)}><strong>{place.name}</strong><span>{place.area}</span></button></li>
        ))}
        {found.length === 0 ? <li><p>Nothing by that name in this preview, which knows 11 places around Tokyo and the lake.</p></li> : null}
      </ul>
    </div>
  );
}

/** Every payment of the trip, straight from the optimizer's assignments. */
function CardPlan({ onOpen }: { onOpen: (id: string) => void }) {
  const payable = trip.report.japan_sample.stops.filter(stop => stop.payment_state === "payable");
  return (
    <ul className={styles.cards}>
      {payable.map(stop => {
        const assignment = tickets[stop.itinerary_poi_id]?.assignment;
        if (!assignment) return null;
        return (
          <li key={stop.stop_id}>
            <button type="button" onClick={() => onOpen(stop.itinerary_poi_id)}>
              <span><strong>{stop.title}</strong><b>{formatMinor(assignment.line.amount_minor, currency)}</b></span>
              <span><em>{cardLabel(assignment.card_id)}</em> via {channelLabel(assignment.channel)}</span>
              <span>
                +{formatPoints(assignment.points_earned)} points, est. {formatMinor(assignment.points_value_minor, currency)}
                {assignment.forex_fee_minor > 0 ? `, less ${formatMinor(assignment.forex_fee_minor, currency)} forex fee` : ""}
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
