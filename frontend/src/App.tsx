import { useEffect } from "react";
import { LogOut, ShieldAlert } from "lucide-react";

import { LoginPage } from "@/features/auth/LoginPage";
import { LiveMapPage } from "@/features/tracking/LiveMapPage";
import { useAuthStore } from "@/stores/auth";

function Splash() {
  return (
    <main className="flex min-h-full items-center justify-center bg-slate-100 p-6">
      <p className="text-sm font-medium text-slate-600">Loading SAJO VTS...</p>
    </main>
  );
}

function NoTrackingAccess() {
  const user = useAuthStore((state) => state.user);
  const logout = useAuthStore((state) => state.logout);
  return (
    <main className="flex min-h-full items-center justify-center bg-slate-100 p-6">
      <section className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 text-center shadow-sm">
        <ShieldAlert className="mx-auto text-amber-500" size={28} />
        <h1 className="mt-3 text-lg font-semibold text-brand-900">Live map is not available</h1>
        <p className="mt-2 text-sm leading-6 text-slate-600">
          This account needs a company membership with the tracking permission to view the
          live map.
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
  if (!permissions.includes("tracking.read")) {
    return <NoTrackingAccess />;
  }
  return <LiveMapPage />;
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
