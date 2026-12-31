import { useCallback, useEffect, useMemo, useState } from "react";
import { Bell, Map as MapIcon, RefreshCw, TriangleAlert, Truck } from "lucide-react";

import { AppShell } from "@/components/AppShell";
import { useIsMobile } from "@/hooks/useIsMobile";
import { LiveMap } from "@/features/tracking/LiveMap";
import { formatLabel, severityClass, statusMeta } from "@/features/tracking/presentation";
import { useTrackingSocket, type SocketStatus } from "@/hooks/useTrackingSocket";
import {
  fetchActiveVehicles,
  fetchCurrentPositions,
  fetchRecentAlerts,
} from "@/services/api";
import { useAuthStore } from "@/stores/auth";
import type {
  AlertFeedItem,
  AlertRead,
  CurrentPositionRead,
  LivePosition,
  Vehicle,
  WsAlertMessage,
  WsPositionMessage,
} from "@/types/api";
import { formatDateTime, formatRelativeTime, formatSpeed, shortId } from "@/utils/format";

interface VehicleRow {
  id: string;
  registrationNumber: string;
  position: LivePosition | null;
}

const SOCKET_STYLES: Record<
  SocketStatus,
  { label: string; pillClass: string; dotClass: string }
> = {
  connecting: {
    label: "Connecting",
    pillClass: "border-slate-200 bg-slate-50 text-slate-600",
    dotClass: "animate-pulse bg-slate-400",
  },
  live: {
    label: "Live",
    pillClass: "border-emerald-200 bg-emerald-50 text-emerald-700",
    dotClass: "bg-emerald-500",
  },
  reconnecting: {
    label: "Reconnecting",
    pillClass: "border-amber-200 bg-amber-50 text-amber-700",
    dotClass: "animate-pulse bg-amber-500",
  },
  forbidden: {
    label: "No live access",
    pillClass: "border-rose-200 bg-rose-50 text-rose-700",
    dotClass: "bg-rose-500",
  },
  closed: {
    label: "Offline",
    pillClass: "border-slate-200 bg-slate-50 text-slate-600",
    dotClass: "bg-slate-400",
  },
};

const LEGEND_STATUSES = ["moving", "stopped", "offline", "unknown"] as const;

function toLivePosition(position: CurrentPositionRead): LivePosition {
  return {
    latitude: position.latitude,
    longitude: position.longitude,
    fixTime: position.fix_time,
    speedKmh: position.speed_kmh,
    ignition: position.ignition,
    status: position.status,
  };
}

function toAlertFeedItem(alert: AlertRead): AlertFeedItem {
  return {
    id: alert.id,
    vehicleId: alert.vehicle_id,
    registrationNumber: alert.registration_number,
    alertType: alert.alert_type,
    severity: alert.severity,
    status: alert.status,
    occurredAt: alert.occurred_at,
    message: alert.message,
    isNew: false,
  };
}

function toWsAlertFeedItem(message: WsAlertMessage): AlertFeedItem {
  return {
    id: message.id,
    vehicleId: message.vehicle_id,
    registrationNumber: null,
    alertType: message.alert_type,
    severity: message.severity,
    status: message.status,
    occurredAt: message.occurred_at,
    message: message.message,
    isNew: true,
  };
}

export function LiveMapPage() {
  const activeCompanyId = useAuthStore((state) => state.activeCompanyId);
  const permissions = useAuthStore((state) => state.permissions);
  const canReadAlerts = permissions.includes("alerts.read");
  const canReadVehicles = permissions.includes("vehicles.read");

  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [trackedIds, setTrackedIds] = useState<string[]>([]);
  const [registrationById, setRegistrationById] = useState<Record<string, string>>({});
  const [positions, setPositions] = useState<Record<string, LivePosition>>({});
  const [alerts, setAlerts] = useState<AlertFeedItem[]>([]);
  const [selectedVehicleId, setSelectedVehicleId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [refreshNonce, setRefreshNonce] = useState(0);
  const [mobileTab, setMobileTab] = useState<"map" | "vehicles" | "alerts">("map");
  const isMobile = useIsMobile();
  const activeMobileTab: "map" | "vehicles" | "alerts" =
    mobileTab === "alerts" && !canReadAlerts ? "map" : mobileTab;

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      setLoading(true);
      setLoadError(null);
      try {
        const [vehicleList, currentPositions, recentAlerts] = await Promise.all([
          canReadVehicles ? fetchActiveVehicles() : Promise.resolve<Vehicle[]>([]),
          fetchCurrentPositions(),
          canReadAlerts ? fetchRecentAlerts(25) : Promise.resolve<AlertRead[]>([]),
        ]);
        if (cancelled) {
          return;
        }
        setVehicles(vehicleList);
        setTrackedIds(
          vehicleList.length > 0
            ? vehicleList.map((vehicle) => vehicle.id)
            : currentPositions.map((position) => position.vehicle_id),
        );
        const names: Record<string, string> = {};
        for (const position of currentPositions) {
          names[position.vehicle_id] = position.registration_number;
        }
        for (const vehicle of vehicleList) {
          names[vehicle.id] = vehicle.registration_number;
        }
        setRegistrationById(names);
        setPositions(
          Object.fromEntries(
            currentPositions.map((position): [string, LivePosition] => [
              position.vehicle_id,
              toLivePosition(position),
            ]),
          ),
        );
        setAlerts(recentAlerts.map(toAlertFeedItem));
      } catch (caught) {
        if (!cancelled) {
          setLoadError(
            caught instanceof Error ? caught.message : "Could not load live tracking data.",
          );
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [canReadAlerts, canReadVehicles, refreshNonce]);

  const handlePosition = useCallback((message: WsPositionMessage) => {
    setPositions((previous) => ({
      ...previous,
      [message.vehicle_id]: {
        latitude: message.latitude,
        longitude: message.longitude,
        fixTime: message.fix_time,
        speedKmh: message.speed_kmh,
        ignition: message.ignition,
        status: message.status,
      },
    }));
  }, []);

  const handleAlert = useCallback((message: WsAlertMessage) => {
    setAlerts((previous) => {
      if (previous.some((item) => item.id === message.id)) {
        return previous;
      }
      return [toWsAlertFeedItem(message), ...previous].slice(0, 50);
    });
  }, []);

  const subscriptionIds = useMemo(() => trackedIds.slice(0, 500), [trackedIds]);
  const socketStatus = useTrackingSocket({
    enabled: true,
    companyId: activeCompanyId,
    vehicleIds: subscriptionIds,
    onPosition: handlePosition,
    onAlert: handleAlert,
  });

  const vehicleRows = useMemo<VehicleRow[]>(() => {
    const ids = new Set<string>([
      ...vehicles.map((vehicle) => vehicle.id),
      ...Object.keys(positions),
    ]);
    return [...ids]
      .map((id) => ({
        id,
        registrationNumber: registrationById[id] ?? `Vehicle ${shortId(id)}`,
        position: positions[id] ?? null,
      }))
      .sort((left, right) => left.registrationNumber.localeCompare(right.registrationNumber));
  }, [vehicles, positions, registrationById]);

  const counts = useMemo(() => {
    const result = { moving: 0, stopped: 0, offline: 0 };
    for (const position of Object.values(positions)) {
      if (position.status === "moving") {
        result.moving += 1;
      } else if (position.status === "stopped") {
        result.stopped += 1;
      } else if (position.status === "offline") {
        result.offline += 1;
      }
    }
    return result;
  }, [positions]);

  const socketStyle = SOCKET_STYLES[socketStatus];
  const socketPill = (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-medium ${socketStyle.pillClass}`}
      title="Tracking WebSocket status"
    >
      <span className={`h-1.5 w-1.5 rounded-full ${socketStyle.dotClass}`} />
      {socketStyle.label}
    </span>
  );

  return (
    <AppShell statusSlot={socketPill}>
      <main className="flex min-h-0 flex-1 flex-col overflow-hidden lg:flex-row">
        <div className="flex shrink-0 border-b border-slate-200 bg-white lg:hidden" role="tablist" aria-label="Live map views">
          {(
            [
              { id: "map", label: "Map", icon: <MapIcon size={15} /> },
              { id: "vehicles", label: "Vehicles", icon: <Truck size={15} /> },
              ...(canReadAlerts
                ? [{ id: "alerts" as const, label: "Alerts", icon: <Bell size={15} /> }]
                : []),
            ] as const
          ).map((tab) => {
            const active = activeMobileTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setMobileTab(tab.id)}
                className={`flex min-h-11 flex-1 items-center justify-center gap-1.5 border-b-2 px-2 text-xs font-medium transition ${
                  active
                    ? "border-brand-500 text-brand-700"
                    : "border-transparent text-slate-500"
                }`}
              >
                {tab.icon}
                {tab.label}
                {tab.id === "vehicles" ? ` (${vehicleRows.length})` : null}
                {tab.id === "alerts" ? ` (${alerts.length})` : null}
              </button>
            );
          })}
        </div>
        <aside
          className={`${
            isMobile
              ? activeMobileTab === "vehicles"
                ? "flex min-h-0 flex-1"
                : "hidden"
              : "flex max-h-56 lg:max-h-none lg:w-72"
          } w-full shrink-0 flex-col border-b border-slate-200 bg-white lg:border-b-0 lg:border-r`}
        >
          <div className="border-b border-slate-100 px-4 py-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-800">Vehicles</h2>
              <button
                type="button"
                onClick={() => setRefreshNonce((value) => value + 1)}
                className="rounded-md p-1 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                title="Reload vehicles, positions and alerts"
                aria-label="Reload data"
              >
                <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
              </button>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              {counts.moving} moving · {counts.stopped} stopped · {counts.offline} offline
            </p>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            {vehicleRows.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">
                {loading ? "Loading vehicles..." : "No active vehicles in this company."}
              </p>
            ) : (
              <ul className="space-y-1">
                {vehicleRows.map((row) => {
                  const meta = statusMeta(row.position?.status);
                  const selected = row.id === selectedVehicleId;
                  return (
                    <li key={row.id}>
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedVehicleId(row.id);
                          if (isMobile) {
                            setMobileTab("map");
                          }
                        }}
                        className={`w-full rounded-lg px-2.5 py-2 text-left transition ${
                          selected
                            ? "bg-brand-50 ring-1 ring-brand-100"
                            : "hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="flex min-w-0 items-center gap-2 text-sm font-medium text-slate-800">
                            <span
                              className={`h-2 w-2 shrink-0 rounded-full ${meta.dotClass}`}
                            />
                            <span className="truncate">{row.registrationNumber}</span>
                          </span>
                          <span className="shrink-0 text-[11px] text-slate-500">
                            {meta.label}
                          </span>
                        </div>
                        <div className="mt-1 flex items-center justify-between pl-4 text-[11px] text-slate-500">
                          <span>
                            {row.position
                              ? formatSpeed(row.position.speedKmh)
                              : "Waiting for first fix"}
                          </span>
                          <span
                            title={
                              row.position ? formatDateTime(row.position.fixTime) : undefined
                            }
                          >
                            {row.position
                              ? formatRelativeTime(row.position.fixTime)
                              : ""}
                          </span>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </aside>

        <section
          className={`relative w-full ${
            isMobile
              ? activeMobileTab === "map"
                ? "min-h-0 flex-1"
                : "hidden"
              : "h-[52vh] min-h-[320px] lg:h-auto lg:min-h-0 lg:flex-1"
          }`}
        >
          <LiveMap
            positions={positions}
            labels={registrationById}
            selectedVehicleId={selectedVehicleId}
            onSelectVehicle={setSelectedVehicleId}
          />

          <div className="pointer-events-none absolute left-3 top-3 z-[500] flex flex-wrap gap-2 rounded-lg bg-white/90 px-3 py-1.5 text-[11px] text-slate-600 shadow">
            {LEGEND_STATUSES.map((status) => {
              const meta = statusMeta(status);
              return (
                <span key={status} className="inline-flex items-center gap-1">
                  <span className={`h-2 w-2 rounded-full ${meta.dotClass}`} />
                  {meta.label}
                </span>
              );
            })}
          </div>

          {loadError ? (
            <div className="absolute inset-0 z-[600] flex items-center justify-center bg-slate-900/40 p-4">
              <div className="max-w-sm rounded-xl bg-white p-5 text-center shadow-lg">
                <TriangleAlert className="mx-auto text-amber-500" size={22} />
                <p className="mt-2 text-sm font-medium text-slate-800">
                  Could not load live tracking
                </p>
                <p className="mt-1 text-xs text-slate-600">{loadError}</p>
                <button
                  type="button"
                  onClick={() => setRefreshNonce((value) => value + 1)}
                  className="mt-3 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
                >
                  Try again
                </button>
              </div>
            </div>
          ) : loading ? (
            <div className="absolute inset-0 z-[600] flex items-center justify-center bg-white/70 text-sm text-slate-600">
              Loading live vehicles...
            </div>
          ) : Object.keys(positions).length === 0 ? (
            <div className="pointer-events-none absolute inset-x-0 bottom-6 z-[500] flex justify-center px-4">
              <p className="rounded-full bg-white/95 px-4 py-2 text-center text-xs font-medium text-slate-600 shadow">
                No live positions yet. Vehicles appear after the first GPS fix.
              </p>
            </div>
          ) : null}

          {socketStatus === "forbidden" ? (
            <div className="pointer-events-none absolute inset-x-0 top-12 z-[600] flex justify-center px-4">
              <p className="rounded-full bg-rose-600 px-4 py-1.5 text-center text-xs font-medium text-white shadow">
                Live updates were refused. Check your tracking permission and sign in again.
              </p>
            </div>
          ) : null}
        </section>

        {canReadAlerts ? (
          <aside
            className={`${
              isMobile
                ? activeMobileTab === "alerts"
                  ? "flex min-h-0 flex-1"
                  : "hidden"
                : "flex max-h-72 lg:max-h-none lg:w-80"
            } w-full shrink-0 flex-col border-t border-slate-200 bg-white lg:border-l lg:border-t-0`}
          >
            <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
                <Bell size={15} />
                Alerts
              </h2>
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                {alerts.length}
              </span>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto p-2">
              {alerts.length === 0 ? (
                <p className="px-2 py-4 text-xs text-slate-500">
                  No alerts yet. New alerts for tracked vehicles appear here.
                </p>
              ) : (
                <ul className="space-y-1.5">
                  {alerts.map((alert) => {
                    const vehicleLabel = alert.vehicleId
                      ? (alert.registrationNumber ??
                        registrationById[alert.vehicleId] ??
                        `Vehicle ${shortId(alert.vehicleId)}`)
                      : "Fleet";
                    return (
                      <li key={alert.id}>
                        <button
                          type="button"
                          disabled={!alert.vehicleId}
                          onClick={() => {
                            if (alert.vehicleId) {
                              setSelectedVehicleId(alert.vehicleId);
                              if (isMobile) {
                                setMobileTab("map");
                              }
                            }
                          }}
                          className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                            alert.isNew
                              ? "border-brand-100 bg-brand-50/60"
                              : "border-slate-100 hover:bg-slate-50"
                          } disabled:cursor-default`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="truncate text-xs font-semibold text-slate-800">
                              {vehicleLabel}
                            </span>
                            <span
                              className={`shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${severityClass(alert.severity)}`}
                            >
                              {alert.severity}
                            </span>
                          </div>
                          <p className="mt-1 line-clamp-2 text-xs text-slate-600">
                            {alert.message}
                          </p>
                          <div className="mt-1 flex items-center justify-between text-[10px] uppercase tracking-wide text-slate-400">
                            <span>{formatLabel(alert.alertType)}</span>
                            <span title={formatDateTime(alert.occurredAt)}>
                              {formatRelativeTime(alert.occurredAt)}
                            </span>
                          </div>
                          {alert.isNew ? (
                            <span className="mt-1 inline-block rounded bg-brand-500 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-white">
                              Live
                            </span>
                          ) : null}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </aside>
        ) : null}
      </main>
    </AppShell>
  );
}
