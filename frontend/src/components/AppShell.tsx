import type { ReactNode } from "react";
import {
  Bell,
  Cpu,
  LogOut,
  MapPin,
  Route as RouteIcon,
  Settings,
  BarChart3,
  ShieldCheck,
  Truck,
  User,
  Users,
} from "lucide-react";
import { NavLink } from "react-router-dom";

import { useAuthStore } from "@/stores/auth";

interface AppShellProps {
  children: ReactNode;
  statusSlot?: ReactNode;
}

const NAV_LINK_BASE =
  "inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition";

function navLinkClass({ isActive }: { isActive: boolean }): string {
  return `${NAV_LINK_BASE} ${
    isActive ? "bg-brand-50 text-brand-700 ring-1 ring-brand-100" : "text-slate-600 hover:bg-slate-50"
  }`;
}

export function AppShell({ children, statusSlot }: AppShellProps) {
  const user = useAuthStore((state) => state.user);
  const memberships = useAuthStore((state) => state.memberships);
  const activeCompanyId = useAuthStore((state) => state.activeCompanyId);
  const permissions = useAuthStore((state) => state.permissions);
  const logout = useAuthStore((state) => state.logout);
  const companyName =
    memberships.find((membership) => membership.company_id === activeCompanyId)?.company_name ??
    "My company";
  const canTrack = permissions.includes("tracking.read");
  const canReadVehicles = permissions.includes("vehicles.read");
  const canReadDevices = permissions.includes("devices.read");
  const canReadDrivers = permissions.includes("drivers.read");
  const canReadReports = permissions.includes("reports.read");
  const canReadTrips = permissions.includes("trips.read");
  const canReadAlerts = permissions.includes("alerts.read");
  const canReadGeofences = permissions.includes("geofences.read");
  const canReadUsers = permissions.includes("users.read");
  const canReadCompany = permissions.includes("company.read");

  return (
    <div className="flex h-full flex-col bg-slate-100 text-slate-900">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 sm:px-6">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-brand-500 text-white">
            <MapPin size={18} />
          </div>
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-widest text-brand-500">
              SAJO VTS
            </p>
            <h1 className="text-base font-semibold text-brand-900">{companyName}</h1>
          </div>
          <nav className="ml-2 flex flex-wrap items-center gap-1" aria-label="Main navigation">
            {canTrack ? (
              <NavLink to="/live" className={navLinkClass}>
                <MapPin size={14} />
                Live map
              </NavLink>
            ) : null}
            {canReadVehicles ? (
              <NavLink to="/vehicles" className={navLinkClass}>
                <Truck size={14} />
                Vehicles
              </NavLink>
            ) : null}
            {canReadDevices ? (
              <NavLink to="/devices" className={navLinkClass}>
                <Cpu size={14} />
                Devices
              </NavLink>
            ) : null}
            {canReadDrivers ? (
              <NavLink to="/drivers" className={navLinkClass}>
                <User size={14} />
                Drivers
              </NavLink>
            ) : null}
            {canReadReports ? (
              <NavLink to="/reports" className={navLinkClass}>
                <BarChart3 size={14} />
                Reports
              </NavLink>
            ) : null}
            {canReadTrips ? (
              <NavLink to="/trips" className={navLinkClass}>
                <RouteIcon size={14} />
                Trips
              </NavLink>
            ) : null}
            {canReadAlerts ? (
              <>
                <NavLink to="/alerts" end className={navLinkClass}>
                  <Bell size={14} />
                  Alerts
                </NavLink>
                <NavLink to="/alerts/rules" className={navLinkClass}>
                  <ShieldCheck size={14} />
                  Alert rules
                </NavLink>
              </>
            ) : null}
            {canReadUsers ? (
              <NavLink to="/users" className={navLinkClass}>
                <Users size={14} />
                Users
              </NavLink>
            ) : null}
            {canReadGeofences ? (
              <NavLink to="/geofences" className={navLinkClass}>
                <MapPin size={14} />
                Geofences
              </NavLink>
            ) : null}
            {canReadCompany ? (
              <NavLink to="/settings" className={navLinkClass}>
                <Settings size={14} />
                Settings
              </NavLink>
            ) : null}
          </nav>
        </div>
        <div className="flex items-center gap-3 text-xs">
          {statusSlot}
          <div className="hidden text-right sm:block">
            <p className="font-medium text-slate-800">{user?.full_name ?? "User"}</p>
            <p className="text-slate-500">{user?.email}</p>
          </div>
          <button
            type="button"
            onClick={() => void logout()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 font-medium text-slate-700 transition hover:bg-slate-50"
          >
            <LogOut size={14} />
            Sign out
          </button>
        </div>
      </header>
      {children}
    </div>
  );
}
