"use client";

import React, { useEffect, useRef } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { SimSnapshot } from "@/types/simulation";

interface MapLibreSimProps {
  sim: SimSnapshot | null;
  mapTheme: "light" | "dark";
  hazardMode: string | null;
  onMapClick: (lat: number, lng: number) => void;
}

function destinationPoint(lat: number, lng: number, bearingDeg: number, distM: number): [number, number] {
  const R = 6371000;
  const brg = (bearingDeg * Math.PI) / 180;
  const p1 = (lat * Math.PI) / 180;
  const l1 = (lng * Math.PI) / 180;
  const d = distM / R;
  const p2 = Math.asin(Math.sin(p1) * Math.cos(d) + Math.cos(p1) * Math.sin(d) * Math.cos(brg));
  const l2 =
    l1 + Math.atan2(Math.sin(brg) * Math.sin(d) * Math.cos(p1), Math.cos(d) - Math.sin(p1) * Math.sin(p2));
  return [(l2 * 180) / Math.PI, (p2 * 180) / Math.PI]; // [lng, lat] for GeoJSON
}

function buildConePolygon(lat: number, lng: number, heading: number, rangeM: number, halfAngle = 24): [number, number][] {
  const pts: [number, number][] = [[lng, lat]];
  for (let a = -halfAngle; a <= halfAngle; a += 8) {
    pts.push(destinationPoint(lat, lng, heading + a, rangeM));
  }
  pts.push([lng, lat]);
  return pts;
}

const CARTO_KEY = process.env.NEXT_PUBLIC_CARTO_API_KEY || "";

function buildStyle(theme: "light" | "dark"): string | maplibregl.StyleSpecification {
  if (CARTO_KEY) {
    return theme === "light"
      ? `https://basemaps.cartocdn.com/gl/voyager-gl-style/style.json?key=${CARTO_KEY}`
      : `https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json?key=${CARTO_KEY}`;
  }

  const tileUrl =
    theme === "light"
      ? "https://basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}@2x.png"
      : "https://basemaps.cartocdn.com/rastertiles/dark_all/{z}/{x}/{y}@2x.png";

  return {
    version: 8,
    sources: {
      "carto-tiles": {
        type: "raster",
        tiles: [tileUrl],
        tileSize: 256,
        attribution: "© OpenStreetMap contributors © CARTO",
      },
    },
    layers: [
      {
        id: "carto-base",
        type: "raster",
        source: "carto-tiles",
        minzoom: 0,
        maxzoom: 20,
      },
    ],
  };
}

export default function MapLibreSim({ sim, mapTheme, hazardMode, onMapClick }: MapLibreSimProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markersRef = useRef<Record<string, maplibregl.Marker>>({});
  const hazardMarkersRef = useRef<Record<string, maplibregl.Marker>>({});
  const abMarkersRef = useRef<{ a?: maplibregl.Marker; b?: maplibregl.Marker }>({});
  const lastCenterRef = useRef<string>("");
  const hazardModeRef = useRef<string | null>(hazardMode);
  const onMapClickRef = useRef(onMapClick);

  hazardModeRef.current = hazardMode;
  onMapClickRef.current = onMapClick;

  // Initialize MapLibre once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: buildStyle(mapTheme),
      center: [77.6066, 12.9756],
      zoom: 15.8,
      pitch: 42,
      bearing: 0,
    });

    map.addControl(new maplibregl.NavigationControl({ showCompass: true }), "bottom-right");

    const addDynamicLayers = () => {
      if (!map.getSource("routes-src")) {
        map.addSource("routes-src", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        map.addLayer({
          id: "routes-casing",
          type: "line",
          source: "routes-src",
          paint: { "line-color": "#0F172A", "line-width": 7, "line-opacity": 0.45 },
        });
        map.addLayer({
          id: "routes-line",
          type: "line",
          source: "routes-src",
          paint: {
            "line-color": ["get", "color"],
            "line-width": 4,
            "line-opacity": 0.9,
          },
        });
      }

      if (!map.getSource("cones-src")) {
        map.addSource("cones-src", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        map.addLayer({
          id: "cones-fill",
          type: "fill",
          source: "cones-src",
          paint: {
            "fill-color": ["get", "color"],
            "fill-opacity": 0.14,
          },
        });
      }

      if (!map.getSource("braking-src")) {
        map.addSource("braking-src", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        map.addLayer({
          id: "braking-fill",
          type: "fill",
          source: "braking-src",
          paint: {
            "fill-color": ["get", "color"],
            "fill-opacity": 0.34,
          },
        });
      }
    };

    map.on("load", addDynamicLayers);
    map.on("style.load", addDynamicLayers);

    map.on("click", (e) => {
      if (hazardModeRef.current) {
        onMapClickRef.current(e.lngLat.lat, e.lngLat.lng);
      }
    });

    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Switch Light / Dark map style cleanly
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    map.setStyle(buildStyle(mapTheme));
  }, [mapTheme]);

  // Update GeoJSON routes, cones, braking envelopes & vehicle/hazard markers
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !sim) return;

    const routeKey = sim.route_info
      ? `${sim.route_info.start_lat.toFixed(4)},${sim.route_info.start_lng.toFixed(4)}->${sim.route_info.end_lat.toFixed(4)},${sim.route_info.end_lng.toFixed(4)}`
      : `${sim.center.lat.toFixed(4)},${sim.center.lng.toFixed(4)}`;
    if (lastCenterRef.current !== routeKey) {
      lastCenterRef.current = routeKey;
      if (sim.route_info) {
        const bounds = new maplibregl.LngLatBounds(
          [sim.route_info.start_lng, sim.route_info.start_lat],
          [sim.route_info.end_lng, sim.route_info.end_lat]
        );
        map.fitBounds(bounds, { padding: { top: 180, bottom: 160, left: 100, right: 430 }, maxZoom: 16, duration: 1100 });
      } else {
        map.flyTo({ center: [sim.center.lng, sim.center.lat], zoom: 15.8, duration: 1100 });
      }
    }

    const routeSrc = map.getSource("routes-src") as maplibregl.GeoJSONSource | undefined;
    if (routeSrc) {
      routeSrc.setData({
        type: "FeatureCollection",
        features: sim.vehicles
          .filter((v) => v.planned_path && v.planned_path.length > 1)
          .map((v) => ({
            type: "Feature",
            properties: { color: v.color },
            geometry: {
              type: "LineString",
              coordinates: [[v.lng, v.lat], ...v.planned_path.map(([lat, lng]) => [lng, lat])],
            },
          })),
      });
    }

    const coneSrc = map.getSource("cones-src") as maplibregl.GeoJSONSource | undefined;
    if (coneSrc) {
      coneSrc.setData({
        type: "FeatureCollection",
        features: sim.vehicles.map((v) => ({
          type: "Feature",
          properties: { color: v.sensor_degraded ? "#F59E0B" : v.color },
          geometry: {
            type: "Polygon",
            coordinates: [buildConePolygon(v.lat, v.lng, v.heading_deg, v.sensor_range_m, 22)],
          },
        })),
      });
    }

    const brakeSrc = map.getSource("braking-src") as maplibregl.GeoJSONSource | undefined;
    if (brakeSrc) {
      brakeSrc.setData({
        type: "FeatureCollection",
        features: sim.vehicles.map((v) => ({
          type: "Feature",
          properties: { color: v.status === "BRAKING" || v.status === "EMERGENCY_STOP" ? "#EF4444" : "#F59E0B" },
          geometry: {
            type: "Polygon",
            coordinates: [buildConePolygon(v.lat, v.lng, v.heading_deg, Math.max(8, v.stopping_distance_m), 10)],
          },
        })),
      });
    }

    // Sync Vehicle Markers
    const activeIds = new Set(sim.vehicles.map((v) => v.id));
    for (const [id, marker] of Object.entries(markersRef.current)) {
      if (!activeIds.has(id)) {
        marker.remove();
        delete markersRef.current[id];
      }
    }

    for (const v of sim.vehicles) {
      let marker = markersRef.current[v.id];
      if (!marker) {
        const el = document.createElement("div");
        el.className = "flex flex-col items-center pointer-events-none";
        el.innerHTML = `
          <div data-pill class="mb-1 rounded-full px-2 py-0.5 text-[10px] font-semibold shadow-md whitespace-nowrap bg-slate-900/90 text-white border border-white/15"></div>
          <div data-arrow class="flex h-7 w-7 items-center justify-center rounded-full shadow-lg border-2 border-white">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="white"><path d="M12 2L19 21L12 17L5 21L12 2Z"/></svg>
          </div>
        `;
        marker = new maplibregl.Marker({ element: el, anchor: "center" }).setLngLat([v.lng, v.lat]).addTo(map);
        markersRef.current[v.id] = marker;
      }
      marker.setLngLat([v.lng, v.lat]);
      const el = marker.getElement();
      const pill = el.querySelector("[data-pill]") as HTMLElement;
      const arrow = el.querySelector("[data-arrow]") as HTMLElement;
      if (pill) pill.textContent = `${v.id} · ${v.speed_kmh.toFixed(0)} km/h`;
      if (arrow) {
        arrow.style.backgroundColor = v.color;
        arrow.style.transform = `rotate(${v.heading_deg}deg)`;
      }
    }

    // Sync Obstacle Markers
    const obsIds = new Set(sim.obstacles.map((o) => o.id));
    for (const [id, marker] of Object.entries(hazardMarkersRef.current)) {
      if (!obsIds.has(id)) {
        marker.remove();
        delete hazardMarkersRef.current[id];
      }
    }
    for (const obs of sim.obstacles) {
      let marker = hazardMarkersRef.current[obs.id];
      if (!marker) {
        const el = document.createElement("div");
        el.className =
          obs.kind === "pedestrian"
            ? "rounded-full bg-amber-500 px-2 py-0.5 text-[10px] font-bold text-slate-950 shadow-md border border-white"
            : "rounded-md bg-rose-600 px-2 py-0.5 text-[10px] font-bold text-white shadow-md border border-white";
        el.textContent = obs.kind === "pedestrian" ? "PED" : obs.kind.toUpperCase();
        marker = new maplibregl.Marker({ element: el }).setLngLat([obs.lng, obs.lat]).addTo(map);
        hazardMarkersRef.current[obs.id] = marker;
      } else {
        marker.setLngLat([obs.lng, obs.lat]);
      }
    }

    // Sync Origin (A) and Destination (B) Pins
    if (sim.route_info) {
      const { start_lat, start_lng, end_lat, end_lng } = sim.route_info;
      if (!abMarkersRef.current.a) {
        const elA = document.createElement("div");
        elA.className = "flex h-7 w-7 items-center justify-center rounded-full bg-emerald-600 text-xs font-bold text-white shadow-lg border-2 border-white";
        elA.textContent = "A";
        abMarkersRef.current.a = new maplibregl.Marker({ element: elA }).setLngLat([start_lng, start_lat]).addTo(map);
      } else {
        abMarkersRef.current.a.setLngLat([start_lng, start_lat]);
      }

      if (!abMarkersRef.current.b) {
        const elB = document.createElement("div");
        elB.className = "flex h-7 w-7 items-center justify-center rounded-full bg-rose-600 text-xs font-bold text-white shadow-lg border-2 border-white";
        elB.textContent = "B";
        abMarkersRef.current.b = new maplibregl.Marker({ element: elB }).setLngLat([end_lng, end_lat]).addTo(map);
      } else {
        abMarkersRef.current.b.setLngLat([end_lng, end_lat]);
      }
    }
  }, [sim]);

  return (
    <div className="relative h-full w-full">
      <div
        ref={containerRef}
        className={`h-full w-full ${hazardMode ? "cursor-crosshair" : ""}`}
      />
    </div>
  );
}
