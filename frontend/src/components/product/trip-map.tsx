"use client";

import { useEffect, useRef, useState } from "react";
import type { Map as MaplibreMap } from "maplibre-gl";
import { CoverImage } from "@/components/product/city-cover";
import { coverFor } from "@/lib/scenes/scenes";
import { MAP_PIN, paintDusk } from "@/themes/dusk-map";
import type { DraftItineraryOutput as DraftItinerary, ItineraryDayOutput } from "@/lib/api";

const REGION_CENTROIDS: Record<string, { lat: number; lng: number }> = {
  SIN: { lat: 1.3521, lng: 103.8198 },
  BOM: { lat: 19.076, lng: 72.8777 },
  DXB: { lat: 25.2048, lng: 55.2708 },
  NYC: { lat: 40.7128, lng: -74.006 },
  LON: { lat: 51.5074, lng: -0.1278 },
  PAR: { lat: 48.8566, lng: 2.3522 },
  VIE: { lat: 48.2082, lng: 16.3738 },
  MIL: { lat: 45.4642, lng: 9.19 },
  XCO: { lat: 45.987, lng: 9.262 },
  XIN: { lat: 46.6863, lng: 7.8632 },
};

interface TripMapProps {
  destination?: string;
  mapData?: {
    origin?: { lat: number; lng: number };
    destination: { lat: number; lng: number };
  };
  label?: string;
  itinerary?: DraftItinerary;
}

export function TripMap({ destination, mapData, itinerary }: TripMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [loadError, setLoadError] = useState(false);

  // Extract all plotted POIs with real catalog coordinates
  const validPoints: {
    poi_id: string;
    name: string;
    lat: number;
    lon: number;
    dayIndex: number;
    itemIndex: number;
  }[] = [];

  if (itinerary?.days) {
    itinerary.days.forEach((day: ItineraryDayOutput, dayIndex: number) => {
      if (day.items) {
        day.items.forEach((item, itemIndex) => {
          if (item.lat != null && item.lon != null) {
            validPoints.push({
              poi_id: item.poi_id,
              name: item.name || item.poi_id,
              lat: item.lat,
              lon: item.lon,
              dayIndex,
              itemIndex,
            });
          }
        });
      }
    });
  }

  const destCentroid =
    (destination ? REGION_CENTROIDS[destination.toUpperCase()] : undefined) ||
    mapData?.destination || { lat: 1.3521, lng: 103.8198 };

  const pointsKey = validPoints.map((p) => `${p.poi_id}:${p.lat}:${p.lon}`).join("|");

  useEffect(() => {
    let map: MaplibreMap | null = null;

    if (validPoints.length === 0) {
      return;
    }

    const init = async () => {
      try {
        // The stylesheet is what pins markers to their places; without it they stack in the corner.
        const [maplibregl] = await Promise.all([import("maplibre-gl"), import("maplibre-gl/dist/maplibre-gl.css")]);
        // The bundler does not serve MapLibre's worker, and without it no streets are drawn.
        maplibregl.setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");
        if (!containerRef.current) return;

        const centerLng = validPoints[0]?.lon ?? destCentroid.lng;
        const centerLat = validPoints[0]?.lat ?? destCentroid.lat;

        const m = new maplibregl.Map({
          container: containerRef.current,
          style: "https://tiles.openfreemap.org/styles/liberty",
          center: [centerLng, centerLat],
          zoom: 12,
          interactive: false,
          // Credited in the page footer; this container is hidden from assistive technology.
          attributionControl: false,
        });

        m.once("style.load", () => paintDusk(m));

        // Plot real coordinates without fake offsets
        validPoints.forEach((point) => {
          // The number is the day, matching the numbered days in the list.
          const el = document.createElement("div");
          Object.assign(el.style, {
            display: "flex", alignItems: "center", justifyContent: "center",
            width: "30px", height: "30px", borderRadius: "50%",
            background: MAP_PIN.fill, color: MAP_PIN.text, border: `2px solid ${MAP_PIN.edge}`,
            fontSize: "14px", fontWeight: "700",
          });
          el.textContent = String(point.dayIndex + 1);

          new maplibregl.Marker({ element: el })
            .setLngLat([point.lon, point.lat])
            .addTo(m);
        });

        if (validPoints.length > 1) {
          const bounds = new maplibregl.LngLatBounds();
          validPoints.forEach((p) => bounds.extend([p.lon, p.lat]));
          m.fitBounds(bounds, { padding: 72, maxZoom: 14 });
        }

        map = m;
      } catch {
        setLoadError(true);
      }
    };

    init();

    return () => {
      map?.remove();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pointsKey, destCentroid.lat, destCentroid.lng]);

  const frame = "relative isolate aspect-[4/3] overflow-hidden rounded-lg bg-deep lg:aspect-auto lg:h-[min(calc(100dvh-7rem),680px)]";

  if (loadError || validPoints.length === 0) {
    return (
      <div className={`${frame} on-deep flex items-end p-6 text-[15px] text-on-deep`}>
        <CoverImage view={coverFor(destination)} sizes="(min-width: 1024px) 540px, 100vw" className="-z-20" />
        <div aria-hidden="true" className="cover-shade-foot absolute inset-0 -z-10" />
        {loadError ? "Map unavailable — check your connection" : "Map unavailable for these activities."}
      </div>
    );
  }

  return (
    <div className={frame}>
      {/* `inert` accessibility isolation */}
      <div className="absolute inset-0" aria-hidden="true" inert>
        <div ref={containerRef} className="size-full" data-testid="map-container" aria-hidden="true" />
      </div>
    </div>
  );
}
