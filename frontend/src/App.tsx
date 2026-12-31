import { useEffect } from "react";
import { LogOut, ShieldAlert } from "lucide-react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { AlertRulesPage } from "@/features/alerts/AlertRulesPage";
import { AlertsPage } from "@/features/alerts/AlertsPage";
import { CctvPage } from "@/features/cctv/CctvPage";
import { LoginPage } from "@/features/auth/LoginPage";
import { DevicesPage } from "@/features/devices/DevicesPage";
import { DriversPage } from "@/features/drivers/DriversPage";
import { GeofencesPage } from "@/features/geofences/GeofencesPage";
import { ReportsPage } from "@/features/reports/ReportsPage";
import { LiveMapPage } from "@/features/tracking/LiveMapPage";
import { TripsPage } from "@/features/trips/TripsPage";
import { SettingsPage } from "@/features/settings/SettingsPage";
import { UsersPage } from "@/features/users/UsersPage";
import { VehiclesPage } from "@/features/vehicles/VehiclesPage";
import { useAuthStore } from "@/stores/auth";

function Splash() {
  return (
    <main className="flex min-h-full items-center justify-center bg-slate-100 p-6">
      <p className="text-sm font-medium text-slate-600">Loading SAJO VTS...</p>
    </main>
  );
}

function NoModuleAccess() {
  const user = useAuthStore((state) => state.user);
  const logout = useAuthStore((state) => state.logout);
  return (
    <main className="flex min-h-full items-center justify-center bg-slate-100 p-6">
      <section className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 text-center shadow-sm">
        <ShieldAlert className="mx-auto text-amber-500" size={28} />
        <h1 className="mt-3 text-lg font-semibold text-brand-900">SAJO VTS is not available</h1>
        <p className="mt-2 text-sm leading-6 text-slate-600">
          This account needs a company membership with the tracking, vehicles, devices,
          users, trips or alerts permission to open SAJO VTS.
        </p>
        {user ? (
          <p className="mt-1 text-xs text-slate-500">Signed in as {user.email}</p>
        ) : null}
        <button
          type="button"
          onClick={() => void logout()}
          className="mt-5 inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
        >
          <LogOut size={14} />
          Sign out
        </button>
      </section>
    </main>
  );
}

function AuthenticatedApp() {
  const permissions = useAuthStore((state) => state.permissions);
  const can = (permission: string) => permissions.includes(permission);
  const canTrack = can("tracking.read");
  const canReadVehicles = can("vehicles.read");
  const canReadDevices = can("devices.read");
  const canReadDrivers = can("drivers.read");
  const canReadReports = can("reports.read");
  const canReadUsers = can("users.read");
  const canReadCompany = can("company.read");
  const canReadTrips = can("trips.read");
  const canReadAlerts = can("alerts.read");
  const canReadGeofences = can("geofences.read");
  const canReadCctv = can("cctv.read");
  const home =
    [
      { allowed: canTrack, path: "/live" },
      { allowed: canReadAlerts, path: "/alerts" },
      { allowed: canReadTrips, path: "/trips" },
      { allowed: canReadVehicles, path: "/vehicles" },
      { allowed: canReadDevices, path: "/devices" },
      { allowed: canReadCctv, path: "/cctv" },
      { allowed: canReadDrivers, path: "/drivers" },
      { allowed: canReadReports, path: "/reports" },
      { allowed: canReadUsers, path: "/users" },
      { allowed: canReadCompany, path: "/settings" },
    ].find((module) => module.allowed)?.path ?? "";
  if (!home) {
    return <NoModuleAccess />;
  }
  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/live"
          element={canTrack ? <LiveMapPage /> : <Navigate to={home} replace />}
        />
        <Route
          path="/trips"
          element={canReadTrips ? <TripsPage /> : <Navigate to={home} replace />}
        />
        <Route
          path="/vehicles"
          element={canReadVehicles ? <VehiclesPage /> : <Navigate to={home} replace />}
        />
        <Route
          path="/devices"
          element={canReadDevices ? <DevicesPage /> : <Navigate to={home} replace />}
        />
        <Route
          path="/cctv"
          element={canReadCctv ? <CctvPage /> : <Navigate to={home} replace />}
        />
        <Route
          path="/drivers"
          element={canReadDrivers ? <DriversPage /> : <Navigate to={home} replace />}
        />
        <Route
          path="/reports"
          element={canReadReports ? <ReportsPage /> : <Navigate to={home} replace />}
        />
        <Route
          path="/users"
          element={canReadUsers ? <UsersPage /> : <Navigate to={home} replace />}
        />
        <Route
          path="/settings"
          element={canReadCompany ? <SettingsPage /> : <Navigate to={home} replace />}
        />
        <Route
          path="/company/settings"
          element={canReadCompany ? <SettingsPage /> : <Navigate to={home} replace />}
        />
        <Route
          path="/alerts"
          element={canReadAlerts ? <AlertsPage /> : <Navigate to={home} replace />}
        />
        <Route
          path="/alerts/rules"
          element={canReadAlerts ? <AlertRulesPage /> : <Navigate to={home} replace />}
        />
        <Route
          path="/geofences"
          element={canReadGeofences ? <GeofencesPage /> : <Navigate to={home} replace />}
        />
        <Route path="*" element={<Navigate to={home} replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default function App() {
  const status = useAuthStore((state) => state.status);
  const restore = useAuthStore((state) => state.restore);

  useEffect(() => {
    void restore();
  }, [restore]);

  if (status === "loading") {
    return <Splash />;
  }
  if (status === "anonymous") {
    return <LoginPage />;
  }
  return <AuthenticatedApp />;
}
