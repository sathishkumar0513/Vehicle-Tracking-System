import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

import { statusMeta } from "@/features/tracking/presentation";
import type { LivePosition } from "@/types/api";
import { escapeHtml, formatDateTime, formatSpeed } from "@/utils/format";

interface LiveMapProps {
  positions: Record<string, LivePosition>;
  labels: Record<string, string>;
  selectedVehicleId: string | null;
  onSelectVehicle: (vehicleId: string) => void;
}

const INDIA_CENTER: L.LatLngTuple = [20.5937, 78.9629];
const DEFAULT_ZOOM = 5;

function popupHtml(label: string, position: LivePosition): string {
  const meta = statusMeta(position.status);
  const ignition =
    position.ignition === null ? "Unknown" : position.ignition ? "On" : "Off";
  return `
    <div style="min-width:180px;font-size:12px;line-height:1.55">
      <div style="font-weight:600;font-size:13px;margin-bottom:2px">${escapeHtml(label)}</div>
      <div>Status: ${escapeHtml(meta.label)}</div>
      <div>Speed: ${escapeHtml(formatSpeed(position.speedKmh))}</div>
      <div>Ignition: ${ignition}</div>
      <div>Fix time: ${escapeHtml(formatDateTime(position.fixTime))}</div>
    </div>
  `;
}

export function LiveMap({
  positions,
  labels,
  selectedVehicleId,
  onSelectVehicle,
}: LiveMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markersRef = useRef(new Map<string, L.CircleMarker>());
  const hasFitRef = useRef(false);
  const lastFocusedRef = useRef<string | null>(null);
  const onSelectRef = useRef(onSelectVehicle);
  onSelectRef.current = onSelectVehicle;

  // Create the Leaflet map once for the lifetime of this component.
  useEffect(() => {
    const container = containerRef.current;
    if (!container) {
      return;
    }
    const map = L.map(container, { zoomControl: true }).setView(INDIA_CENTER, DEFAULT_ZOOM);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
      markersRef.current.clear();
      hasFitRef.current = false;
      lastFocusedRef.current = null;
    };
  }, []);

  // Create, move and restyle one marker per vehicle with a known position.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) {
      return;
    }
    const activeIds = new Set(Object.keys(positions));
    for (const [id, marker] of markersRef.current) {
      if (!activeIds.has(id)) {
        marker.remove();
        markersRef.current.delete(id);
      }
    }

    for (const [id, position] of Object.entries(positions)) {
      const label = labels[id] ?? `Vehicle ${id.slice(0, 8)}`;
      const meta = statusMeta(position.status);
      let marker = markersRef.current.get(id);
      if (!marker) {
        marker = L.circleMarker([position.latitude, position.longitude], {
          radius: 8,
          weight: 2,
          color: "#ffffff",
          fillColor: meta.markerColor,
          fillOpacity: 0.95,
        });
        marker.addTo(map);
        marker.bindTooltip(escapeHtml(label), {
          permanent: true,
          direction: "top",
          offset: [0, -6],
          className: "vehicle-label",
        });
        marker.bindPopup(popupHtml(label, position));
        marker.on("click", () => onSelectRef.current(id));
        markersRef.current.set(id, marker);
      } else {
        marker.setLatLng([position.latitude, position.longitude]);
        marker.setStyle({ fillColor: meta.markerColor });
        marker.setTooltipContent(escapeHtml(label));
        marker.setPopupContent(popupHtml(label, position));
      }
    }

    // Fit all vehicles once when the first positions arrive.
    const entries = Object.values(positions);
    if (!hasFitRef.current && entries.length > 0) {
      const bounds = L.latLngBounds(
        entries.map((position) => [position.latitude, position.longitude] as L.LatLngTuple),
      );
      if (bounds.isValid()) {
        map.fitBounds(bounds.pad(0.25), { maxZoom: 13 });
        hasFitRef.current = true;
      }
    }
  }, [positions, labels]);

  // When the sidebar selects a vehicle, move to its marker and open its popup.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) {
      return;
    }
    if (!selectedVehicleId) {
      lastFocusedRef.current = null;
      return;
    }
    if (lastFocusedRef.current === selectedVehicleId) {
      return;
    }
    const position = positions[selectedVehicleId];
    if (!position) {
      return;
    }
    map.flyTo(
      [position.latitude, position.longitude],
      Math.max(map.getZoom(), 13),
      { duration: 0.5 },
    );
    markersRef.current.get(selectedVehicleId)?.openPopup();
    lastFocusedRef.current = selectedVehicleId;
  }, [selectedVehicleId, positions]);

  return <div ref={containerRef} className="h-full w-full" />;
}
