export const DRIVER_STATUSES = ["active", "inactive"] as const;

const DRIVER_STATUS_LABELS: Record<string, string> = {
  active: "Active",
  inactive: "Inactive",
};

const DRIVER_STATUS_CLASSES: Record<string, string> = {
  active: "bg-emerald-100 text-emerald-800",
  inactive: "bg-slate-100 text-slate-600",
};

export interface DriverFormValues {
  fullName: string;
  phone: string;
  licenseNumber: string;
  licenseExpiry: string;
  status: string;
  notes: string;
}

export function driverStatusLabel(status: string): string {
  return DRIVER_STATUS_LABELS[status] ?? status;
}

export function driverStatusClass(status: string): string {
  return DRIVER_STATUS_CLASSES[status] ?? "bg-slate-100 text-slate-700";
}

export function driverFormFrom(driver: { full_name: string; phone: string | null; license_number: string | null; license_expiry: string | null; status: string; notes: string | null }): DriverFormValues {
  return {
    fullName: driver.full_name,
    phone: driver.phone ?? "",
    licenseNumber: driver.license_number ?? "",
    licenseExpiry: driver.license_expiry ? driver.license_expiry.slice(0, 10) : "",
    status: driver.status,
    notes: driver.notes ?? "",
  };
}

export function defaultDriverForm(): DriverFormValues {
  return {
    fullName: "",
    phone: "",
    licenseNumber: "",
    licenseExpiry: "",
    status: "active",
    notes: "",
  };
}