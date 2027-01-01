"use client";

import React, { useState, useId } from "react";
import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Footprints,
  GripVertical,
  Plus,
  Replace,
  Trash2,
} from "lucide-react";
import {
  DndContext,
  DragOverlay,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  TouchSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import {
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";

import type {
  AddItem,
  DraftItineraryOutput,
  ItineraryItemOutput,
  LineAssignment,
  MoveItem,
  RemoveItem,
  ReorderDay,
  ReplaceItem,
} from "@/lib/api";
import { formatDay } from "@/lib/plan/dates";
import { payWith, whyPayWith } from "@/lib/plan/card-names";
import { CardChip } from "./card-face";
import { MoneyText } from "./money-text";
import { TrustChip } from "./trust-chip";
import { ActivityPickerDialog } from "./activity-picker-dialog";
import { TripadvisorRatingButton } from "./tripadvisor-rating-button";

const ICON_BUTTON = "inline-flex size-11 cursor-pointer items-center justify-center rounded-md text-text-muted transition-colors hover:bg-accent-2 hover:text-primary disabled:cursor-not-allowed disabled:opacity-40";

interface ItineraryTimelineProps {
  itinerary: DraftItineraryOutput;
  assignments?: LineAssignment[];
  destination?: string;
  tripadvisorEnabled?: boolean;
  /** Without it the days are read-only: nothing to drag, move, swap or remove. */
  onEdit?: (
    edit:
      | ({ op: "move_item" } & MoveItem)
      | ({ op: "remove_item" } & RemoveItem)
      | ({ op: "reorder_day" } & ReorderDay)
      | ({ op: "add_item" } & AddItem)
      | ({ op: "replace_item" } & ReplaceItem)
  ) => void;
  isRecomputing?: boolean;
}

interface SortableTimelineItemProps {
  readOnly: boolean;
  item: ItineraryItemOutput;
  destination: string;
  tripadvisorEnabled: boolean;
  dayIndex: number;
  itemIndex: number;
  totalDays: number;
  totalItemsInDay: number;
  assignment?: LineAssignment;
  isRecomputing?: boolean;
  onMoveWithinDay: (dayIndex: number, itemIndex: number, direction: "up" | "down") => void;
  onMoveBetweenDays: (fromDayIndex: number, itemIndex: number, direction: "prev" | "next") => void;
  onRemove: (dayIndex: number, itemIndex: number) => void;
  onOpenReplace: (dayIndex: number, poiId: string) => void;
  expandedExplanation: string | null;
  onToggleExplanation: (poiId: string) => void;
}

function SortableTimelineItem({
  readOnly,
  item,
  destination,
  tripadvisorEnabled,
  dayIndex,
  itemIndex,
  totalDays,
  totalItemsInDay,
  assignment,
  isRecomputing,
  onMoveWithinDay,
  onMoveBetweenDays,
  onRemove,
  onOpenReplace,
  expandedExplanation,
  onToggleExplanation,
}: SortableTimelineItemProps) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: `${dayIndex}:${item.poi_id}`,
    disabled: isRecomputing || readOnly,
  });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
  };

  const isExpanded = expandedExplanation === item.poi_id;
  const isPayable = assignment && assignment.line.amount_minor > 0;

  const name = item.name || item.poi_id;
  const details = [item.start_hint, item.category].filter(Boolean).join(", ");

  return (
    <li ref={setNodeRef} style={style} className={isDragging ? "opacity-30" : ""}>
      {item.travel_from_previous && (
        <p className="flex items-center gap-2.5 py-2 pl-4 text-[14px] text-text-muted" data-testid={`travel-${itemIndex}`}>
          <Footprints aria-hidden="true" className="size-4 shrink-0" />
          <span>Travel: {item.travel_from_previous.duration_min} min ({item.travel_from_previous.status}) via {item.travel_from_previous.source}</span>
        </p>
      )}
      <div className="rounded-xl border border-border bg-surface transition-[border-color,box-shadow] hover:border-text-faint hover:shadow-1">
        <div className={readOnly ? "flex items-start gap-1 px-4 pb-4 pt-2" : "flex items-start gap-1 pb-4 pl-1 pr-4 pt-3"}>
          {!readOnly && <button
            type="button"
            {...attributes}
            {...listeners}
            disabled={isRecomputing}
            className={`${ICON_BUTTON} shrink-0 cursor-grab touch-none active:cursor-grabbing`}
            aria-label={`Drag handle for ${name}`}
            title="Drag to reorder"
          >
            <GripVertical className="size-4" />
          </button>}
          <div className="min-w-0 flex-1 pt-1.5">
            <h4 className="break-words text-[17px] font-semibold leading-snug text-text">{name}</h4>
            {details ? <p className="mt-0.5 text-[15px] text-text-muted first-letter:uppercase">{details}</p> : null}
          {item.evidence && (
            <span data-testid="evidence-badge" className="mt-2 inline-block">
              <TrustChip
                variant={item.evidence.needs_verification ? "needs-verification" : "verified"}
                label={item.evidence.needs_verification ? "Needs verification" : item.evidence.status}
              />
            </span>
          )}
          </div>

        {!readOnly && <div className="-mr-2 flex max-w-24 shrink-0 flex-wrap items-center justify-end sm:max-w-none">
          {itemIndex > 0 && (
            <button
              type="button"
              disabled={isRecomputing}
              onClick={() => onMoveWithinDay(dayIndex, itemIndex, "up")}
              className={ICON_BUTTON}
              aria-label={`Move ${item.name || item.poi_id} up`}
              title="Move up"
            >
              <ArrowUp className="size-[18px]" />
            </button>
          )}

          {itemIndex < totalItemsInDay - 1 && (
            <button
              type="button"
              disabled={isRecomputing}
              onClick={() => onMoveWithinDay(dayIndex, itemIndex, "down")}
              className={ICON_BUTTON}
              aria-label={`Move ${item.name || item.poi_id} down`}
              title="Move down"
            >
              <ArrowDown className="size-[18px]" />
            </button>
          )}

          {dayIndex > 0 && (
            <button
              type="button"
              disabled={isRecomputing}
              onClick={() => onMoveBetweenDays(dayIndex, itemIndex, "prev")}
              className={ICON_BUTTON}
              aria-label={`Move ${item.name || item.poi_id} to day ${dayIndex}`}
              title={`Move to day ${dayIndex}`}
            >
              <ChevronLeft className="size-[18px]" />
            </button>
          )}

          {dayIndex < totalDays - 1 && (
            <button
              type="button"
              disabled={isRecomputing}
              onClick={() => onMoveBetweenDays(dayIndex, itemIndex, "next")}
              className={ICON_BUTTON}
              aria-label={`Move ${item.name || item.poi_id} to day ${dayIndex + 2}`}
              title={`Move to day ${dayIndex + 2}`}
            >
              <ChevronRight className="size-[18px]" />
            </button>
          )}

          <button
            type="button"
            disabled={isRecomputing}
            onClick={() => onOpenReplace(dayIndex, item.poi_id)}
            className={ICON_BUTTON}
            aria-label={`Replace ${item.name || item.poi_id}`}
            title="Replace activity"
          >
            <Replace className="size-[18px]" />
          </button>

          <button
            type="button"
            disabled={isRecomputing}
            onClick={() => onRemove(dayIndex, itemIndex)}
            className={`${ICON_BUTTON} hover:text-danger`}
            aria-label={`Remove ${item.name || item.poi_id}`}
            title="Remove activity"
          >
            <Trash2 className="size-[18px]" />
          </button>
        </div>}
        </div>

        {isPayable && assignment && (
          <div className="mx-4 border-t border-border" data-testid="attached-payment-guidance">
            <div className="flex flex-wrap items-center justify-between gap-x-3 py-1.5">
              <div className="flex items-center gap-2.5 text-[15px] font-semibold text-text">
                <CardChip cardId={assignment.card_id} />
                <span data-testid="card-badge">{payWith(assignment.card_id)}</span>
              </div>
              <button
                type="button"
                onClick={() => onToggleExplanation(item.poi_id)}
                className="inline-flex min-h-11 cursor-pointer items-center gap-1 text-[15px] font-semibold text-primary transition-colors hover:text-primary-hover"
                aria-expanded={isExpanded}
                aria-label={whyPayWith(assignment.card_id, name).label}
              >
                <span>{whyPayWith(assignment.card_id, name).text}</span>
                {isExpanded ? <ChevronUp className="size-4" /> : <ChevronDown className="size-4" />}
              </button>
            </div>
            {isExpanded && (
              <div className="space-y-2 pb-4 text-[15px] leading-relaxed text-text-muted">
                {(assignment.explanation || []).map((exp, idx) => <p key={idx}>{exp}</p>)}
                {assignment.forex_fee_minor > 0 && (
                  <p>Forex fee accounted: <MoneyText minor={assignment.forex_fee_minor} currency={assignment.line.currency} /></p>
                )}
                <TrustChip variant="verified" label="Optimized via deterministic rules" />
              </div>
            )}
          </div>
        )}
        {tripadvisorEnabled && (
          <TripadvisorRatingButton
            destination={destination}
            placeId={item.poi_id}
            placeName={name}
          />
        )}
      </div>
    </li>
  );
}

export function ItineraryTimeline({
  itinerary,
  assignments,
  destination = "SIN",
  tripadvisorEnabled = false,
  onEdit,
  isRecomputing,
}: ItineraryTimelineProps) {
  const dndContextId = useId();
  const [activeDragId, setActiveDragId] = useState<string | null>(null);
  const [expandedExplanation, setExpandedExplanation] = useState<string | null>(null);

  // Activity Picker Dialog state
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickerMode, setPickerMode] = useState<"add" | "replace">("add");
  const [pickerDayIndex, setPickerDayIndex] = useState(0);
  const [pickerReplaceOldPoiId, setPickerReplaceOldPoiId] = useState<string | undefined>(undefined);

  const sensors = useSensors(
    useSensor(PointerSensor, {
      activationConstraint: { distance: 5 },
    }),
    useSensor(TouchSensor, {
      activationConstraint: { delay: 250, tolerance: 5 },
    }),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    })
  );

  const handleDragStart = (event: DragStartEvent) => {
    setActiveDragId(String(event.active.id));
  };

  const handleDragEnd = (event: DragEndEvent) => {
    const { active, over } = event;
    setActiveDragId(null);
    if (!over || active.id === over.id || !onEdit) return;

    const [activeDayStr, activePoiId] = String(active.id).split(":");
    const [overDayStr] = String(over.id).split(":");

    const activeDayIdx = parseInt(activeDayStr || "0", 10);
    const overDayIdx = parseInt(overDayStr || "0", 10);

    const targetDay = itinerary.days[overDayIdx];
    if (!targetDay || !targetDay.items) return;

    const targetPos = targetDay.items.findIndex(
      (item) => `${overDayIdx}:${item.poi_id}` === String(over.id)
    );

    if (targetPos === -1) return;

    onEdit({
      op: "move_item",
      poi_id: activePoiId || "",
      from_day_index: activeDayIdx,
      to_day_index: overDayIdx,
      position: targetPos,
    });
  };

  const handleMoveWithinDay = (dayIndex: number, itemIndex: number, direction: "up" | "down") => {
    if (!onEdit) return;
    const day = itinerary.days[dayIndex];
    if (!day?.items) return;
    const targetIndex = direction === "up" ? itemIndex - 1 : itemIndex + 1;
    if (targetIndex < 0 || targetIndex >= day.items.length) return;

    const item = day.items[itemIndex];
    if (!item) return;

    onEdit({
      op: "move_item",
      poi_id: item.poi_id,
      from_day_index: dayIndex,
      to_day_index: dayIndex,
      position: targetIndex,
    });
  };

  const handleMoveBetweenDays = (fromDayIndex: number, itemIndex: number, direction: "prev" | "next") => {
    if (!onEdit) return;
    const toDayIndex = direction === "prev" ? fromDayIndex - 1 : fromDayIndex + 1;
    if (toDayIndex < 0 || toDayIndex >= itinerary.days.length) return;

    const sourceDay = itinerary.days[fromDayIndex];
    const targetDay = itinerary.days[toDayIndex];
    if (!sourceDay?.items || !targetDay) return;

    const item = sourceDay.items[itemIndex];
    if (!item) return;

    const targetPos = targetDay.items?.length ?? 0;
    onEdit({
      op: "move_item",
      poi_id: item.poi_id,
      from_day_index: fromDayIndex,
      to_day_index: toDayIndex,
      position: targetPos,
    });
  };

  const handleRemove = (dayIndex: number, itemIndex: number) => {
    if (!onEdit) return;
    const day = itinerary.days[dayIndex];
    if (!day?.items) return;
    const item = day.items[itemIndex];
    if (!item) return;

    onEdit({
      op: "remove_item",
      poi_id: item.poi_id,
      day_index: dayIndex,
    });
  };

  const handleOpenAdd = (dayIndex: number) => {
    setPickerMode("add");
    setPickerDayIndex(dayIndex);
    setPickerReplaceOldPoiId(undefined);
    setPickerOpen(true);
  };

  const handleOpenReplace = (dayIndex: number, oldPoiId: string) => {
    setPickerMode("replace");
    setPickerDayIndex(dayIndex);
    setPickerReplaceOldPoiId(oldPoiId);
    setPickerOpen(true);
  };

  const handlePickerSelect = (selectedPoiId: string) => {
    if (!onEdit) return;

    if (pickerMode === "add") {
      const day = itinerary.days[pickerDayIndex];
      const position = day?.items?.length ?? 0;
      onEdit({
        op: "add_item",
        poi_id: selectedPoiId,
        day_index: pickerDayIndex,
        position,
      });
    } else if (pickerMode === "replace" && pickerReplaceOldPoiId) {
      onEdit({
        op: "replace_item",
        old_poi_id: pickerReplaceOldPoiId,
        new_poi_id: selectedPoiId,
        day_index: pickerDayIndex,
      });
    }
  };

  const toggleExplanation = (poiId: string) => {
    setExpandedExplanation((prev) => (prev === poiId ? null : poiId));
  };

  // Find dragged item for overlay
  let draggedItem: ItineraryItemOutput | null = null;
  if (activeDragId) {
    const [dStr, pId] = activeDragId.split(":");
    const dIdx = parseInt(dStr || "0", 10);
    draggedItem = itinerary.days[dIdx]?.items?.find((it) => it.poi_id === pId) || null;
  }

  return (
    <div className="relative">
      {itinerary.itinerary_quality === "fallback" && (
        <div className="mb-4">
          <TrustChip variant="warning" label="Best-effort itinerary — review before booking" />
        </div>
      )}

      {isRecomputing && (
        <p role="status" className="mb-4 rounded-lg bg-accent-2 px-4 py-3 text-[15px] text-text">Recomputing itinerary & payment strategy...</p>
      )}

      <DndContext
        id={dndContextId}
        sensors={sensors}
        collisionDetection={closestCenter}
        onDragStart={handleDragStart}
        onDragEnd={handleDragEnd}
      >
        <div className="space-y-10">
            {itinerary.days.map((day, dayIndex) => {
              const sortableIds = (day.items || []).map((item) => `${dayIndex}:${item.poi_id}`);
              const notes: [string, string[]][] = [
                ["Unmet needs", day.unmet_needs ?? []],
                ["Rejections", (day.rejections ?? []).map((rej) => `${rej.place_id}: ${rej.detail} (${rej.code})`)],
              ];

              return (
                <section key={dayIndex} aria-label={`Day ${dayIndex + 1}`} className="day relative pl-12 sm:pl-14">
                  {dayIndex < itinerary.days.length - 1 ? <span aria-hidden="true" className="absolute -bottom-10 left-[17px] top-9 w-0.5 bg-accent-1"><span className="day-line block size-full origin-top bg-accent-3" /></span> : null}
                  <span aria-hidden="true" className="absolute left-0 top-0 flex size-9 items-center justify-center rounded-full bg-accent-3 text-[16px] font-bold tabular-nums text-text">{dayIndex + 1}</span>
                  <h3 className="mb-4 flex min-h-9 items-center text-[19px] font-semibold tracking-[-0.01em] text-text">
                    <time dateTime={day.date}>{formatDay(day.date)}</time>
                  </h3>

                  {notes.map(([title, list], n) => list.length > 0 ? (
                    <div key={title} className="mb-4 rounded-lg bg-warning/10 px-4 py-3 text-[15px]" data-testid={n === 0 ? "day-unmet" : undefined}>
                      <p className="font-semibold text-warning-text">{title}</p>
                      <ul className="mt-1 space-y-1 text-text">{list.map((line, idx) => <li key={idx}>{line}</li>)}</ul>
                    </div>
                  ) : null)}

                  <SortableContext items={sortableIds} strategy={verticalListSortingStrategy}>
                    {day.items && day.items.length > 0 ? (
                      <ol className="itinerary-list space-y-2.5">
                        {day.items.map((item, itemIndex) => {
                          const assignment = assignments?.find(
                            (a) => a.line.id === item.poi_id || a.line.id === `poi:${item.poi_id}`
                          );

                          return (
                            <SortableTimelineItem
                              key={`${dayIndex}:${item.poi_id}`}
                              item={item}
                              destination={destination}
                              tripadvisorEnabled={tripadvisorEnabled}
                              dayIndex={dayIndex}
                              itemIndex={itemIndex}
                              totalDays={itinerary.days.length}
                              totalItemsInDay={day.items?.length ?? 0}
                              assignment={assignment}
                              isRecomputing={isRecomputing}
                              readOnly={!onEdit}
                              onMoveWithinDay={handleMoveWithinDay}
                              onMoveBetweenDays={handleMoveBetweenDays}
                              onRemove={handleRemove}
                              onOpenReplace={handleOpenReplace}
                              expandedExplanation={expandedExplanation}
                              onToggleExplanation={toggleExplanation}
                            />
                          );
                        })}
                      </ol>
                    ) : (
                      <p className="py-1 text-[16px] text-text-muted">Nothing planned yet</p>
                    )}
                  </SortableContext>

                  {onEdit && (
                    <button
                      type="button"
                      disabled={isRecomputing}
                      onClick={() => handleOpenAdd(dayIndex)}
                      className="mt-3 inline-flex min-h-11 cursor-pointer items-center gap-2 text-[15px] font-semibold text-primary transition-colors hover:text-primary-hover disabled:cursor-not-allowed disabled:opacity-40"
                      aria-label={`Add activity to day ${dayIndex + 1}`}
                    >
                      <Plus className="size-4" />
                      <span>Add activity to Day {dayIndex + 1}</span>
                    </button>
                  )}
                </section>
              );
            })}
        </div>

        <DragOverlay>
          {draggedItem ? (
            <div className="rounded-lg border border-primary bg-surface p-4 text-[17px] font-semibold text-text shadow-3">
              {draggedItem.name || draggedItem.poi_id}
            </div>
          ) : null}
        </DragOverlay>
      </DndContext>

      <ActivityPickerDialog
        isOpen={pickerOpen}
        onClose={() => setPickerOpen(false)}
        destination={destination}
        onSelect={handlePickerSelect}
        title={pickerMode === "add" ? `Add Activity to Day ${pickerDayIndex + 1}` : "Replace Activity"}
        currentPoiId={pickerReplaceOldPoiId}
      />
    </div>
  );
}
