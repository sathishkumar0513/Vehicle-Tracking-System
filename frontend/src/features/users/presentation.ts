import type { CompanyUserRead, RoleRead } from "@/types/api";

export const USER_STATUSES = ["active", "suspended"] as const;

const USER_STATUS_LABELS: Record<string, string> = {
  active: "Active",
  suspended: "Suspended",
};

const USER_STATUS_CLASSES: Record<string, string> = {
  active: "bg-emerald-100 text-emerald-800",
  suspended: "bg-amber-100 text-amber-800",
};

const ROLE_LABELS: Record<string, string> = {
  company_admin: "Company Admin",
  fleet_manager: "Fleet Manager",
  dispatcher: "Dispatcher",
  viewer: "Viewer",
};

const ROLE_CLASSES: Record<string, string> = {
  company_admin: "bg-brand-50 text-brand-700",
  fleet_manager: "bg-emerald-50 text-emerald-700",
  dispatcher: "bg-amber-50 text-amber-700",
  viewer: "bg-slate-100 text-slate-600",
};

export interface InviteFormValues {
  email: string;
  role: string;
  fullName: string;
  password: string;
  phone: string;
}

export interface EditUserFormValues {
  fullName: string;
  phone: string;
  role: string;
  status: string;
}

export function userStatusLabel(status: string): string {
  return USER_STATUS_LABELS[status] ?? status;
}

export function userStatusClass(status: string): string {
  return USER_STATUS_CLASSES[status] ?? "bg-slate-100 text-slate-700";
}

export function roleLabel(code: string, roles: RoleRead[] = []): string {
  return roles.find((role) => role.code === code)?.name ?? ROLE_LABELS[code] ?? code;
}

export function roleClass(code: string): string {
  return ROLE_CLASSES[code] ?? "bg-slate-100 text-slate-700";
}

export function defaultInviteForm(roleCodes: string[]): InviteFormValues {
  const role = roleCodes.includes("viewer") ? "viewer" : roleCodes[0] ?? "viewer";
  return {
    email: "",
    role,
    fullName: "",
    password: "",
    phone: "",
  };
}

export function editFormFrom(user: CompanyUserRead): EditUserFormValues {
  return {
    fullName: user.full_name,
    phone: user.phone ?? "",
    role: user.role,
    status: user.status,
  };
}
