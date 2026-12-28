import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

import type { TripPointRead } from "@/types/api";

interface TripMapProps {
  points: TripPointRead[];
}

const INDIA_CENTER: L.LatLngTuple = [20.5937, 78.9629];

export function TripMap({ points }: TripMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);

  // Create the Leaflet map once for the lifetime of this component.
  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return;
    }
    const map = L.map(container, { zoomControl: true }).setView(INDIA_CENTER, 5);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    const layer = L.layerGroup().addTo(map);
    mapRef.current = map;
    layerRef.current = layer;
    return () => {
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
    };
  }, []);

  // Draw the route line and start/end markers for the current trip.
  useEffect(() => {
    const map = mapRef.current;
    const layer = layerRef.current;
    if (!map || !layer) {
      return;
    }
    layer.clearLayers();
    if (points.length === 0) {
      return;
    }
    const coords = points.map(
      (point) => [point.latitude, point.longitude] as L.LatLngTuple,
    );
    if (coords.length > 1) {
      L.polyline(coords, { color: "#1f5fa8", weight: 4, opacity: 0.85 }).addTo(layer);
    }
    L.circleMarker(coords[0], {
      radius: 7,
      weight: 2,
      color: "#ffffff",
      fillColor: "#10b981",
      fillOpacity: 0.95,
    })
      .addTo(layer)
      .bindTooltip("Start");
    if (coords.length > 1) {
      L.circleMarker(coords[coords.length - 1], {
        radius: 7,
        weight: 2,
        color: "#ffffff",
        fillColor: "#ef4444",
        fillOpacity: 0.95,
      })
        .addTo(layer)
        .bindTooltip("End");
    }
    const bounds = L.latLngBounds(coords);
    if (bounds.isValid()) {
      map.fitBounds(bounds.pad(0.2), { maxZoom: 15 });
    }
  }, [points]);

  return <div ref={containerRef} className="h-full w-full" />;
}
