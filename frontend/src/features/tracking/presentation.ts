export interface StatusMeta {
  label: string;
  dotClass: string;
  markerColor: string;
}

export const STATUS_META: Record<string, StatusMeta> = {
  moving: { label: "Moving", dotClass: "bg-emerald-500", markerColor: "#10b981" },
  stopped: { label: "Stopped", dotClass: "bg-amber-500", markerColor: "#f59e0b" },
  offline: { label: "Offline", dotClass: "bg-slate-400", markerColor: "#94a3b8" },
  unknown: { label: "Unknown", dotClass: "bg-sky-500", markerColor: "#0ea5e9" },
};

export const NO_POSITION_META: StatusMeta = {
  label: "No position",
  dotClass: "bg-slate-300",
  markerColor: "#cbd5e1",
};

export function statusMeta(status: string | null | undefined): StatusMeta {
  if (!status) {
    return NO_POSITION_META;
  }
  return STATUS_META[status] ?? STATUS_META.unknown;
}

export const SEVERITY_CLASSES: Record<string, string> = {
  low: "bg-slate-100 text-slate-700",
  medium: "bg-sky-100 text-sky-800",
  high: "bg-amber-100 text-amber-800",
  critical: "bg-rose-100 text-rose-800",
};

export function severityClass(severity: string): string {
  return SEVERITY_CLASSES[severity] ?? "bg-slate-100 text-slate-700";
}

export function formatLabel(value: string): string {
  return value.replaceAll("_", " ");
}
