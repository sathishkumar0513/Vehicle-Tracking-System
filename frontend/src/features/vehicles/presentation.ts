export const VEHICLE_STATUSES = ["active", "inactive", "maintenance"] as const;

export const FUEL_TYPES = [
  "petrol",
  "diesel",
  "cng",
  "lpg",
  "electric",
  "hybrid",
  "other",
] as const;

const VEHICLE_STATUS_LABELS: Record<string, string> = {
  active: "Active",
  inactive: "Inactive",
  maintenance: "Maintenance",
};

const VEHICLE_STATUS_CLASSES: Record<string, string> = {
  active: "bg-emerald-100 text-emerald-800",
  inactive: "bg-slate-100 text-slate-600",
  maintenance: "bg-amber-100 text-amber-800",
};

const FUEL_TYPE_LABELS: Record<string, string> = {
  petrol: "Petrol",
  diesel: "Diesel",
  cng: "CNG",
  lpg: "LPG",
  electric: "Electric",
  hybrid: "Hybrid",
  other: "Other",
};

export interface VehicleFormValues {
  registrationNumber: string;
  category: string;
  status: string;
  manufacturer: string;
  model: string;
  year: string;
  fuelType: string;
  odometerKm: string;
  chassisNumber: string;
  engineNumber: string;
  registrationExpiry: string;
  insuranceExpiry: string;
  fitnessExpiry: string;
}

export function vehicleStatusLabel(status: string): string {
  return VEHICLE_STATUS_LABELS[status] ?? status;
}

export function vehicleStatusClass(status: string): string {
  return VEHICLE_STATUS_CLASSES[status] ?? "bg-slate-100 text-slate-700";
}

export function fuelTypeLabel(fuelType: string): string {
  return FUEL_TYPE_LABELS[fuelType] ?? fuelType;
}

export function defaultVehicleForm(categoryCodes: string[]): VehicleFormValues {
  const category =
    categoryCodes.find((code) => code === "bus") ?? categoryCodes[0] ?? "other";
  return {
    registrationNumber: "",
    category,
    status: "active",
    manufacturer: "",
    model: "",
    year: "",
    fuelType: "",
    odometerKm: "",
    chassisNumber: "",
    engineNumber: "",
    registrationExpiry: "",
    insuranceExpiry: "",
    fitnessExpiry: "",
  };
}

export function formatOdometer(odometerKm: string | number | null | undefined): string {
  if (odometerKm === null || odometerKm === undefined || odometerKm === "") {
    return "—";
  }
  const numeric = Number(odometerKm);
  if (!Number.isFinite(numeric)) {
    return "—";
  }
  return `${numeric.toLocaleString(undefined, { maximumFractionDigits: 1 })} km`;
}
