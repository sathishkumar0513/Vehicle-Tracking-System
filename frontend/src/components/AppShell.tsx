import { useEffect, useState, type ReactNode } from "react";
import {
  Bell,
  Cpu,
  LogOut,
  MapPin,
  MoreHorizontal,
  Moon,
  Route as RouteIcon,
  Settings,
  BarChart3,
  ShieldCheck,
  Sun,
  Truck,
  User,
  Users,
  Video,
  X,
} from "lucide-react";
import { NavLink, useLocation } from "react-router-dom";

import { useAuthStore } from "@/stores/auth";
import { useThemeStore } from "@/stores/theme";

interface AppShellProps {
  children: ReactNode;
  statusSlot?: ReactNode;
}

interface NavItem {
  to: string;
  label: string;
  icon: ReactNode;
  primary?: boolean;
  end?: boolean;
}

const NAV_LINK_BASE =
  "inline-flex shrink-0 items-center gap-0.5 whitespace-nowrap rounded-lg px-1 py-1.5 text-[11px] font-medium transition 2xl:gap-1 2xl:px-2 2xl:text-xs";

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
  const theme = useThemeStore((state) => state.theme);
  const toggleTheme = useThemeStore((state) => state.toggleTheme);
  const location = useLocation();
  const [moreOpen, setMoreOpen] = useState(false);
  const companyName =
    memberships.find((membership) => membership.company_id === activeCompanyId)?.company_name ??
    "My company";
  const canTrack = permissions.includes("tracking.read");
  const canReadVehicles = permissions.includes("vehicles.read");
  const canReadDevices = permissions.includes("devices.read");
  const canReadCctv = permissions.includes("cctv.read");
  const canReadDrivers = permissions.includes("drivers.read");
  const canReadReports = permissions.includes("reports.read");
  const canReadTrips = permissions.includes("trips.read");
  const canReadAlerts = permissions.includes("alerts.read");
  const canReadGeofences = permissions.includes("geofences.read");
  const canReadUsers = permissions.includes("users.read");
  const canReadCompany = permissions.includes("company.read");

  const links: NavItem[] = [];
  if (canTrack) links.push({ to: "/live", label: "Live map", icon: <MapPin size={14} />, primary: true });
  if (canReadVehicles) links.push({ to: "/vehicles", label: "Vehicles", icon: <Truck size={14} />, primary: true });
  if (canReadDevices) links.push({ to: "/devices", label: "Devices", icon: <Cpu size={14} /> });
  if (canReadCctv) links.push({ to: "/cctv", label: "CCTV", icon: <Video size={14} /> });
  if (canReadDrivers) links.push({ to: "/drivers", label: "Drivers", icon: <User size={14} /> });
  if (canReadReports) links.push({ to: "/reports", label: "Reports", icon: <BarChart3 size={14} /> });
  if (canReadTrips) links.push({ to: "/trips", label: "Trips", icon: <RouteIcon size={14} />, primary: true });
  if (canReadAlerts) {
    links.push({ to: "/alerts", label: "Alerts", icon: <Bell size={14} />, primary: true, end: true });
    links.push({ to: "/alerts/rules", label: "Alert rules", icon: <ShieldCheck size={14} /> });
  }
  if (canReadUsers) links.push({ to: "/users", label: "Users", icon: <Users size={14} /> });
  if (canReadGeofences) links.push({ to: "/geofences", label: "Geofences", icon: <MapPin size={14} /> });
  if (canReadCompany) links.push({ to: "/settings", label: "Settings", icon: <Settings size={14} /> });

  const primaryLinks = links.filter((item) => item.primary);

  useEffect(() => {
    setMoreOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!moreOpen) {
      return;
    }
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previous;
    };
  }, [moreOpen]);

  return (
    <div className="flex h-full flex-col bg-slate-100 text-slate-900">
      <header className="flex flex-nowrap items-center justify-between gap-2 border-b border-slate-200 bg-white px-3 py-2.5 lg:py-3 2xl:px-4">
        <div className="flex min-w-0 flex-1 items-center gap-1 2xl:gap-2">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-500 text-white">
            <MapPin size={18} />
          </div>
          <div className="min-w-0 shrink whitespace-nowrap lg:shrink-0">
            <p className="text-[11px] font-semibold uppercase tracking-widest text-brand-500">
              SAJO VTS
            </p>
            <h1 className="truncate text-sm font-semibold text-brand-900 2xl:text-base">
              {companyName}
            </h1>
          </div>
          <nav
            className="-mx-0.5 -my-0.5 hidden min-w-0 flex-1 flex-nowrap items-center gap-0 overflow-x-auto overflow-y-hidden px-0.5 py-0.5 lg:flex 2xl:gap-0.5"
            aria-label="Main navigation"
          >
            {links.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={navLinkClass}
              >
                {item.icon}
                {item.label}
              </NavLink>
            ))}
          </nav>
        </div>
        <div className="flex shrink-0 items-center gap-1 text-xs 2xl:gap-2">
          {statusSlot}
          <div className="hidden whitespace-nowrap text-right lg:block">
            <p className="font-medium text-slate-800">{user?.full_name ?? "User"}</p>
            <p className="text-slate-500">{user?.email}</p>
          </div>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            className="inline-flex min-h-9 items-center justify-center rounded-lg border border-slate-200 px-2 py-1.5 text-slate-700 transition hover:bg-slate-50 2xl:px-2.5"
          >
            {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
          </button>
          <button
            type="button"
            onClick={() => void logout()}
            aria-label="Sign out"
            className="inline-flex min-h-9 items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 px-2.5 py-1.5 font-medium text-slate-700 transition hover:bg-slate-50 lg:px-3"
          >
            <LogOut size={14} />
            <span className="hidden lg:inline">Sign out</span>
          </button>
        </div>
      </header>

      {children}

      <nav
        className="flex shrink-0 items-stretch border-t border-slate-200 bg-white pb-[env(safe-area-inset-bottom)] lg:hidden"
        aria-label="Mobile navigation"
      >
        {primaryLinks.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              `flex min-h-14 flex-1 flex-col items-center justify-center gap-0.5 px-1 py-1.5 text-[10px] font-medium transition ${
                isActive ? "text-brand-600" : "text-slate-500"
              }`
            }
          >
            <span
              className={`flex h-7 w-12 items-center justify-center rounded-full ${
                location.pathname === item.to ||
                (!item.end && item.to !== "/alerts" && location.pathname.startsWith(`${item.to}/`))
                  ? "bg-brand-50"
                  : ""
              }`}
            >
              <span className="[&>svg]:h-[18px] [&>svg]:w-[18px]">{item.icon}</span>
            </span>
            <span className="max-w-full truncate">{item.label === "Live map" ? "Live" : item.label}</span>
          </NavLink>
        ))}
        <button
          type="button"
          onClick={() => setMoreOpen(true)}
          className="flex min-h-14 flex-1 flex-col items-center justify-center gap-0.5 px-1 py-1.5 text-[10px] font-medium text-slate-500 transition"
        >
          <span className="flex h-7 w-12 items-center justify-center rounded-full">
            <MoreHorizontal size={18} />
          </span>
          <span>More</span>
        </button>
      </nav>

      {moreOpen ? (
        <div
          className="fixed inset-0 z-[1200] flex flex-col justify-end bg-slate-900/40 lg:hidden"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              setMoreOpen(false);
            }
          }}
        >
          <div className="max-h-[85vh] overflow-y-auto rounded-t-2xl bg-white pb-[env(safe-area-inset-bottom)] shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
              <div className="min-w-0">
                <p className="text-sm font-semibold text-slate-900">Menu</p>
                <p className="truncate text-[11px] text-slate-500">
                  {user?.full_name ?? "User"} · {user?.email}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setMoreOpen(false)}
                aria-label="Close menu"
                className="rounded-lg p-2 text-slate-500 transition hover:bg-slate-100"
              >
                <X size={18} />
              </button>
            </div>
            <div className="grid grid-cols-3 gap-2 p-3">
              {links.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={() => setMoreOpen(false)}
                  className={({ isActive }) =>
                    `flex flex-col items-center justify-center gap-1.5 rounded-xl border px-2 py-3 text-center text-[11px] font-medium transition ${
                      isActive
                        ? "border-brand-200 bg-brand-50 text-brand-700"
                        : "border-slate-200 text-slate-700 hover:bg-slate-50"
                    }`
                  }
                >
                  <span className="[&>svg]:h-5 [&>svg]:w-5">{item.icon}</span>
                  <span className="leading-tight">{item.label}</span>
                </NavLink>
              ))}
            </div>
            <div className="border-t border-slate-100 p-3">
              <button
                type="button"
                onClick={() => void logout()}
                className="inline-flex min-h-10 w-full items-center justify-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
              >
                <LogOut size={15} />
                Sign out
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
