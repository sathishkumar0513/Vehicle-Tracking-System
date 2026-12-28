export const DEVICE_STATUSES = ["active", "inactive", "faulty"] as const;

export const DEVICE_PROTOCOLS = ["gt06", "ais140", "other"] as const;

const DEVICE_STATUS_LABELS: Record<string, string> = {
  active: "Active",
  inactive: "Inactive",
  faulty: "Faulty",
};

const DEVICE_STATUS_CLASSES: Record<string, string> = {
  active: "bg-emerald-100 text-emerald-800",
  inactive: "bg-slate-100 text-slate-600",
  faulty: "bg-rose-100 text-rose-800",
};

const PROTOCOL_LABELS: Record<string, string> = {
  gt06: "GT06",
  ais140: "AIS-140",
  other: "Other",
};

export interface DeviceFormValues {
  imei: string;
  protocol: string;
  status: string;
  manufacturer: string;
  model: string;
  firmwareVersion: string;
  simNumber: string;
  simOperator: string;
  apn: string;
}

export function deviceStatusLabel(status: string): string {
  return DEVICE_STATUS_LABELS[status] ?? status;
}

export function deviceStatusClass(status: string): string {
  return DEVICE_STATUS_CLASSES[status] ?? "bg-slate-100 text-slate-700";
}

export function protocolLabel(protocol: string): string {
  return PROTOCOL_LABELS[protocol] ?? protocol;
}

export function defaultDeviceForm(): DeviceFormValues {
  return {
    imei: "",
    protocol: "gt06",
    status: "active",
    manufacturer: "",
    model: "",
    firmwareVersion: "",
    simNumber: "",
    simOperator: "",
    apn: "",
  };
}

export function normalizeImei(value: string): string {
  return value.replace(/[\s-]+/g, "");
}

export function isValidImei(value: string): boolean {
  return /^[0-9]{15}$/.test(value);
}

export function formatBool(value: boolean | null): string {
  if (value === null) {
    return "—";
  }
  return value ? "Yes" : "No";
}

export function formatBattery(value: string | number | null): string {
  if (value === null || value === "") {
    return "—";
  }
  const numeric = Number(value);
  return Number.isFinite(numeric) ? `${numeric.toFixed(2)} V` : "—";
}
