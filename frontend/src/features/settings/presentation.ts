import type { CompanyRead, CompanySettingsRead } from "@/types/api";

export interface CompanyProfileFormValues {
  name: string;
  email: string;
  phone: string;
  address: string;
  timezone: string;
}

export interface CompanySettingsFormValues {
  timezone: string;
  distance_unit: string;
  speed_unit: string;
  currency: string;
  offline_threshold_minutes: string;
  overspeed_threshold_kmh: string;
  stoppage_threshold_minutes: string;
}

export function profileFormFrom(company: CompanyRead): CompanyProfileFormValues {
  return {
    name: company.name,
    email: company.email ?? "",
    phone: company.phone ?? "",
    address: company.address ?? "",
    timezone: company.timezone,
  };
}

export function settingsFormFrom(settings: CompanySettingsRead): CompanySettingsFormValues {
  return {
    timezone: settings.timezone,
    distance_unit: settings.distance_unit,
    speed_unit: settings.speed_unit,
    currency: settings.currency,
    offline_threshold_minutes: String(settings.offline_threshold_minutes),
    overspeed_threshold_kmh:
      settings.overspeed_threshold_kmh === null || settings.overspeed_threshold_kmh === undefined
        ? ""
        : String(settings.overspeed_threshold_kmh),
    stoppage_threshold_minutes: String(settings.stoppage_threshold_minutes),
  };
}