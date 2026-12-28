import { formatLabel } from "@/features/tracking/presentation";

export const TRIP_STATUSES = ["ongoing", "completed", "invalid"] as const;

const TRIP_STATUS_LABELS: Record<string, string> = {
  ongoing: "Ongoing",
  completed: "Completed",
  invalid: "Invalid",
};

const TRIP_STATUS_CLASSES: Record<string, string> = {
  ongoing: "bg-sky-100 text-sky-800",
  completed: "bg-emerald-100 text-emerald-800",
  invalid: "bg-slate-100 text-slate-600",
};

const TRIP_EVENT_LABELS: Record<string, string> = {
  start: "Trip start",
  end: "Trip end",
  stop: "Stop",
  overspeed: "Overspeed",
  gps_gap: "GPS gap",
  ignition_on: "Ignition on",
  ignition_off: "Ignition off",
};

export function tripStatusLabel(status: string): string {
  return TRIP_STATUS_LABELS[status] ?? formatLabel(status);
}

export function tripStatusClass(status: string): string {
  return TRIP_STATUS_CLASSES[status] ?? "bg-slate-100 text-slate-700";
}

export function tripEventLabel(eventType: string): string {
  return TRIP_EVENT_LABELS[eventType] ?? formatLabel(eventType);
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds)) {
    return "—";
  }
  const total = Math.max(0, Math.round(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const remainingSeconds = total % 60;
  if (hours > 0) {
    return `${hours} h ${minutes} min`;
  }
  if (minutes > 0) {
    return `${minutes} min ${remainingSeconds} s`;
  }
  return `${remainingSeconds} s`;
}

export function formatDistance(km: number | null | undefined): string {
  if (km === null || km === undefined || Number.isNaN(km)) {
    return "—";
  }
  return `${km.toFixed(2)} km`;
}
