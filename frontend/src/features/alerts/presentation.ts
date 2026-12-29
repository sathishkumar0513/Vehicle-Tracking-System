import { formatLabel } from "@/features/tracking/presentation";
import type { AlertRead, AlertRuleRead } from "@/types/api";
import { shortId } from "@/utils/format";

export const ALERT_STATUSES = ["open", "acknowledged", "resolved"] as const;

export const ALERT_TYPES = [
  "overspeed",
  "offline",
  "ignition_on",
  "ignition_off",
  "geofence_entry",
  "geofence_exit",
  "power_disconnect",
  "device_online",
  "emergency",
  "unusual_stoppage",
] as const;

const ALERT_STATUS_LABELS: Record<string, string> = {
  open: "Open",
  acknowledged: "Acknowledged",
  resolved: "Resolved",
};

const ALERT_STATUS_CLASSES: Record<string, string> = {
  open: "bg-rose-100 text-rose-800",
  acknowledged: "bg-amber-100 text-amber-800",
  resolved: "bg-emerald-100 text-emerald-800",
};

const ALERT_TYPE_LABELS: Record<string, string> = {
  overspeed: "Overspeed",
  offline: "Offline",
  ignition_on: "Ignition on",
  ignition_off: "Ignition off",
  geofence_entry: "Geofence entry",
  geofence_exit: "Geofence exit",
  power_disconnect: "Power disconnect",
  device_online: "Device online",
  emergency: "Emergency",
  unusual_stoppage: "Unusual stoppage",
};

const CHANNEL_LABELS: Record<string, string> = {
  in_app: "In app",
  email: "Email",
  sms: "SMS",
  whatsapp: "WhatsApp",
};

const DELIVERY_STATUS_CLASSES: Record<string, string> = {
  sent: "bg-emerald-100 text-emerald-800",
  failed: "bg-rose-100 text-rose-800",
  pending: "bg-amber-100 text-amber-800",
};

export function alertStatusLabel(status: string): string {
  return ALERT_STATUS_LABELS[status] ?? status;
}

export function alertStatusClass(status: string): string {
  return ALERT_STATUS_CLASSES[status] ?? "bg-slate-100 text-slate-700";
}

export function alertTypeLabel(alertType: string): string {
  return ALERT_TYPE_LABELS[alertType] ?? formatLabel(alertType);
}

export function channelLabel(channel: string): string {
  return CHANNEL_LABELS[channel] ?? channel;
}

export function deliveryStatusClass(status: string): string {
  return DELIVERY_STATUS_CLASSES[status] ?? "bg-slate-100 text-slate-700";
}

export function vehicleLabel(alert: AlertRead): string {
  if (!alert.vehicle_id) {
    return "Fleet";
  }
  return alert.registration_number ?? `Vehicle ${shortId(alert.vehicle_id)}`;
}

export const SEVERITIES = ["low", "medium", "high", "critical"] as const;

export const THRESHOLD_CONFIG: Record<
  string,
  { key: string; label: string; defaultValue: string }
> = {
  overspeed: { key: "speed_kmh", label: "Speed threshold (km/h)", defaultValue: "60" },
  offline: { key: "offline_minutes", label: "Offline after (minutes)", defaultValue: "15" },
  unusual_stoppage: {
    key: "stoppage_minutes",
    label: "Stoppage after (minutes)",
    defaultValue: "30",
  },
};

export function isGeofenceAlertType(alertType: string): boolean {
  return alertType === "geofence_entry" || alertType === "geofence_exit";
}

export interface RuleFormValues {
  name: string;
  description: string;
  alertType: string;
  severity: string;
  vehicleId: string;
  geofenceIds: string[];
  thresholdValue: string;
  cooldownSeconds: string;
  isActive: boolean;
}

export function defaultRuleForm(alertType: string): RuleFormValues {
  return {
    name: "",
    description: "",
    alertType,
    severity: "medium",
    vehicleId: "",
    geofenceIds: [],
    thresholdValue: THRESHOLD_CONFIG[alertType]?.defaultValue ?? "",
    cooldownSeconds: "0",
    isActive: true,
  };
}

export function thresholdKey(alertType: string): string | null {
  return THRESHOLD_CONFIG[alertType]?.key ?? null;
}

export function thresholdValue(rule: AlertRuleRead): string {
  const key = thresholdKey(rule.alert_type);
  if (!key) {
    return "";
  }
  const value = rule.threshold[key];
  return value === undefined || value === null ? "" : String(value);
}

export function thresholdSummary(rule: AlertRuleRead): string {
  const key = thresholdKey(rule.alert_type);
  if (!key) {
    return "No threshold";
  }
  const value = rule.threshold[key];
  if (value === undefined || value === null) {
    return "—";
  }
  if (key === "speed_kmh") {
    return `Speed above ${String(value)} km/h`;
  }
  if (key === "offline_minutes") {
    return `Offline for ${String(value)} min`;
  }
  return `Stoppage for ${String(value)} min`;
}

export function ruleScopeLabel(rule: AlertRuleRead): string {
  if (!rule.vehicle_id) {
    return "All vehicles";
  }
  return rule.vehicle_registration_number ?? `Vehicle ${shortId(rule.vehicle_id)}`;
}

export function geofenceScopeLabel(rule: AlertRuleRead): string {
  if (rule.geofence_ids.length === 0) {
    return rule.deleted_geofence_ids.length > 0
      ? "Selected geofences were deleted"
      : "All geofences";
  }
  return rule.geofence_ids
    .map((geofenceId, index) => {
      const name = rule.geofence_names[index] ?? geofenceId;
      return rule.inactive_geofence_ids.includes(geofenceId)
        ? `${name} (inactive)`
        : name;
    })
    .join(", ");
}

export function formatCooldown(seconds: number): string {
  if (seconds <= 0) {
    return "No cooldown";
  }
  if (seconds % 3600 === 0) {
    const hours = seconds / 3600;
    return `${hours} h cooldown`;
  }
  if (seconds % 60 === 0) {
    const minutes = seconds / 60;
    return `${minutes} min cooldown`;
  }
  return `${seconds} s cooldown`;
}
