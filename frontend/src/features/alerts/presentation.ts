import { formatLabel } from "@/features/tracking/presentation";
import type { AlertRead } from "@/types/api";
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
