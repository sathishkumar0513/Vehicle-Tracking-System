import { useEffect, useState } from "react";
import { Download, RefreshCw, TriangleAlert } from "lucide-react";

import { AppShell } from "@/components/AppShell";
import {
  fetchDailyReport,
  fetchDeviceHealthReport,
  fetchDistanceReport,
  createReportExport,
  downloadReportExport,
  fetchReportExport,
  retryReportExport,
  fetchFleetUtilizationReport,
  fetchReportExports,
  fetchAllGeofences,
  fetchAllVehicles,
  fetchIdleReport,
  fetchOfflineVehiclesReport,
  fetchOverspeedReport,
} from "@/services/api";
import { useAuthStore } from "@/stores/auth";
import type {
  DailyMovementRow,
  DeviceHealthRow,
  DistanceRow,
  FleetUtilizationRow,
  GeofenceRead,
  IdleRow,
  Vehicle,
  OfflineVehicleRow,
  OverspeedRow,
  ReportExportRead,
} from "@/types/api";
import { formatDateTime, todayIso, weekAgoIso } from "@/utils/format";

const INPUT_CLASS = "rounded-lg border border-slate-300 px-3 py-2 text-sm";

export function ReportsPage() {
  const permissions = useAuthStore((state) => state.permissions);
  const canExport = permissions.includes("reports.export") && permissions.includes("reports.read");
  const canReadGeofences = permissions.includes("geofences.read");
  const canReadVehicles = permissions.includes("vehicles.read");

  const [startDate, setStartDate] = useState(weekAgoIso());
  const [endDate, setEndDate] = useState(todayIso());
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [recentExports, setRecentExports] = useState<ReportExportRead[]>([]);
  const [loadingExports, setLoadingExports] = useState(false);

  const [geofences, setGeofences] = useState<GeofenceRead[]>([]);
  const [geofenceId, setGeofenceId] = useState("");
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [vehicleId, setVehicleId] = useState("");
  const [geofenceFormat, setGeofenceFormat] = useState<"csv" | "json">("csv");
  const [exportingGeofence, setExportingGeofence] = useState(false);
  const [retryingExportId, setRetryingExportId] = useState<string | null>(null);

  const [utilization, setUtilization] = useState<FleetUtilizationRow | null>(null);
  const [distance, setDistance] = useState<DistanceRow[]>([]);
  const [idle, setIdle] = useState<IdleRow[]>([]);
  const [daily, setDaily] = useState<DailyMovementRow[]>([]);
  const [overspeed, setOverspeed] = useState<OverspeedRow[]>([]);
  const [offline, setOffline] = useState<OfflineVehicleRow[]>([]);
  const [health, setHealth] = useState<DeviceHealthRow[]>([]);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const [u, d, i, da, o, off, h] = await Promise.all([
        fetchFleetUtilizationReport({ startDate, endDate }),
        fetchDistanceReport({ startDate, endDate }),
        fetchIdleReport({ startDate, endDate }),
        fetchDailyReport({ startDate, endDate }),
        fetchOverspeedReport({ startDate, endDate }),
        fetchOfflineVehiclesReport(30),
        fetchDeviceHealthReport(),
      ]);
      setUtilization(u);
      setDistance(d);
      setIdle(i);
      setDaily(da);
      setOverspeed(o);
      setOffline(off);
      setHealth(h);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load reports.");
    } finally {
      setLoading(false);
    }
  };

  const loadRecentExports = async () => {
    setLoadingExports(true);
    try {
      setRecentExports(await fetchReportExports());
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load recent exports.");
    } finally {
      setLoadingExports(false);
    }
  };

  const handleDownloadExport = async (job: ReportExportRead) => {
    setError(null);
    try {
      await downloadReportExport(job.id, `${job.report_type}.${job.format}`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not download export.");
    }
  };

  const waitForExport = async (initial: ReportExportRead): Promise<ReportExportRead> => {
    let job = initial;
    for (let attempt = 0; attempt < 100; attempt += 1) {
      if (job.status === "completed" || job.status === "failed") return job;
      await new Promise((resolve) => window.setTimeout(resolve, 200));
      job = await fetchReportExport(job.id);
    }
    return job;
  };

  const handleRetryExport = async (job: ReportExportRead) => {
    setRetryingExportId(job.id);
    setError(null);
    try {
      const retried = await retryReportExport(job.id);
      const finished = await waitForExport(retried);
      if (finished.status === "failed") {
        setError(finished.error || "Could not retry export.");
      }
      await loadRecentExports();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not retry export.");
    } finally {
      setRetryingExportId(null);
    }
  };

  const handleExport = async () => {
    setExporting(true);
    setError(null);
    try {
      const exportJob = await createReportExport({
        report_type: "fleet-utilization",
        format: "csv",
        start_date: startDate,
        end_date: endDate,
      });
      const finished = await waitForExport(exportJob);
      if (finished.status === "failed") {
        setError(finished.error || "Could not export report.");
      } else if (finished.download_url) {
        await downloadReportExport(finished.id, `fleet-utilization.${finished.format}`);
      }
      await loadRecentExports();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not export report.");
    } finally {
      setExporting(false);
    }
  };

  const handleGeofenceExport = async () => {
    setExportingGeofence(true);
    setError(null);
    try {
      const exportJob = await createReportExport({
        report_type: "geofence",
        format: geofenceFormat,
        start_date: startDate,
        end_date: endDate,
        geofence_id: geofenceId || undefined,
        vehicle_id: vehicleId || undefined,
      });
      const finished = await waitForExport(exportJob);
      if (finished.status === "failed") {
        setError(finished.error || "Could not export geofence events.");
      } else if (finished.download_url) {
        await downloadReportExport(finished.id, `geofence.${finished.format}`);
      }
      await loadRecentExports();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not export geofence events.");
    } finally {
      setExportingGeofence(false);
    }
  };

  useEffect(() => {
    void load();
    void loadRecentExports();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!canExport || !canReadGeofences) return;
    fetchAllGeofences()
      .then((items) => setGeofences(items))
      .catch(() => setError("Could not load geofences."));
  }, [canExport, canReadGeofences]);

  useEffect(() => {
    if (!canExport || !canReadVehicles) return;
    let cancelled = false;
    fetchAllVehicles()
      .then((items) => {
        if (!cancelled) setVehicles(items);
      })
      .catch(() => {
        if (!cancelled) setError("Could not load vehicles.");
      });
    return () => {
      cancelled = true;
    };
  }, [canExport, canReadVehicles]);

  return (
    <AppShell>
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto p-4 sm:p-6">
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <label className="text-xs font-medium text-slate-700">
            Start date
            <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className={`${INPUT_CLASS} mt-1`} />
          </label>
          <label className="text-xs font-medium text-slate-700">
            End date
            <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className={`${INPUT_CLASS} mt-1`} />
          </label>
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-brand-500 px-3 py-2 text-xs font-medium text-white transition hover:bg-brand-600 disabled:opacity-50"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            Run reports
          </button>
          <button
            type="button"
            onClick={() => void handleExport()}
            disabled={exporting}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
          >
            Export CSV
          </button>
        </div>

        {error ? (
          <p className="mb-4 flex items-center gap-1.5 text-xs text-rose-700">
            <TriangleAlert size={14} />
            {error}
          </p>
        ) : null}

        {canExport ? (
          <section className="mb-6 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex flex-wrap items-end gap-3">
              <div className="mr-auto">
                <h2 className="text-sm font-semibold text-slate-800">Export geofence events</h2>
                <p className="text-xs text-slate-500">
                  Uses the date range above. Leave geofence empty to export all geofences.
                </p>
              </div>
              {canReadGeofences ? (
                <label className="text-xs font-medium text-slate-700">
                  Geofence
                  <select
                    value={geofenceId}
                    onChange={(e) => setGeofenceId(e.target.value)}
                    className={`${INPUT_CLASS} mt-1 block`}
                  >
                    <option value="">All geofences</option>
                    {geofences.map((g) => (
                      <option key={g.id} value={g.id}>
                        {g.name}
                      </option>
                    ))}
                  </select>
                </label>
              ) : null}
              {canReadVehicles ? (
                <label className="text-xs font-medium text-slate-700">
                  Vehicle
                  <select
                    value={vehicleId}
                    onChange={(e) => setVehicleId(e.target.value)}
                    className={`${INPUT_CLASS} mt-1 block`}
                  >
                    <option value="">All vehicles</option>
                    {vehicles.map((vehicle) => (
                      <option key={vehicle.id} value={vehicle.id}>
                        {vehicle.registration_number}
                      </option>
                    ))}
                  </select>
                </label>
              ) : null}
              <label className="text-xs font-medium text-slate-700">
                Format
                <select
                  value={geofenceFormat}
                  onChange={(e) => setGeofenceFormat(e.target.value as "csv" | "json")}
                  className={`${INPUT_CLASS} mt-1 block`}
                >
                  <option value="csv">CSV</option>
                  <option value="json">JSON</option>
                </select>
              </label>
              <button
                type="button"
                onClick={() => void handleGeofenceExport()}
                disabled={exportingGeofence}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
              >
                <Download size={14} />
                {exportingGeofence ? "Exporting..." : "Export geofence"}
              </button>
            </div>
          </section>
        ) : null}

        <section className="mb-6 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-800">Recent exports</h2>
              <p className="text-xs text-slate-500">
                Files expire after 1 day. Expired exports stay listed for a short time but cannot be downloaded.
              </p>
            </div>
            <button
              type="button"
              onClick={() => void loadRecentExports()}
              disabled={loadingExports}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
            >
              <RefreshCw size={14} className={loadingExports ? "animate-spin" : ""} />
              Refresh
            </button>
          </div>
          <div className="mt-3 overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead>
                <tr className="text-left text-[11px] uppercase text-slate-500">
                  <th className="px-3 py-2">Created</th>
                  <th className="px-3 py-2">Report</th>
                  <th className="px-3 py-2">Format</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Expires</th>
                  <th className="px-3 py-2">Download</th>
                </tr>
              </thead>
              <tbody>
                {recentExports.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-3 py-4 text-center text-xs text-slate-500">
                      {loadingExports ? "Loading exports..." : "No exports yet."}
                    </td>
                  </tr>
                ) : (
                  recentExports.map((job) => {
                    const statusLabel =
                      job.status === "completed"
                        ? job.download_url
                          ? "Ready"
                          : "Expired"
                        : job.status === "failed"
                          ? "Failed"
                          : job.status;
                    return (
                      <tr key={job.id} className="border-t border-slate-100">
                        <td className="px-3 py-2 text-xs">{formatDateTime(job.created_at)}</td>
                        <td className="px-3 py-2 text-xs">{job.report_type}</td>
                        <td className="px-3 py-2 text-xs uppercase">{job.format}</td>
                        <td className="px-3 py-2 text-xs">
                          <div>{statusLabel}</div>
                          {job.status === "failed" && job.error ? (
                            <div className="mt-1 text-[11px] text-rose-700">{job.error}</div>
                          ) : null}
                        </td>
                        <td className="px-3 py-2 text-xs">
                          {job.expires_at ? formatDateTime(job.expires_at) : "—"}
                        </td>
                        <td className="px-3 py-2 text-xs">
                          {job.download_url ? (
                            <button
                              type="button"
                              onClick={() => void handleDownloadExport(job)}
                              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
                            >
                              <Download size={13} />
                              Download
                            </button>
                          ) : job.status === "failed" ? (
                            <button
                              type="button"
                              onClick={() => void handleRetryExport(job)}
                              disabled={retryingExportId === job.id}
                              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
                            >
                              <RefreshCw size={13} className={retryingExportId === job.id ? "animate-spin" : ""} />
                              Retry
                            </button>
                          ) : (
                            <span className="text-slate-400">Unavailable</span>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </section>

        {utilization ? (
          <section className="mb-6 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h2 className="text-sm font-semibold text-slate-800">Fleet utilization</h2>
            <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3">
              <div>
                <dt className="text-[11px] text-slate-500">Total vehicles</dt>
                <dd className="text-base font-semibold">{utilization.total_vehicles}</dd>
              </div>
              <div>
                <dt className="text-[11px] text-slate-500">Active vehicles</dt>
                <dd className="text-base font-semibold">{utilization.active_vehicles}</dd>
              </div>
              <div>
                <dt className="text-[11px] text-slate-500">Vehicles with trips</dt>
                <dd className="text-base font-semibold">{utilization.vehicles_with_trips}</dd>
              </div>
              <div>
                <dt className="text-[11px] text-slate-500">Total distance (km)</dt>
                <dd className="text-base font-semibold">{utilization.total_distance_km.toFixed(2)}</dd>
              </div>
              <div>
                <dt className="text-[11px] text-slate-500">Total trips</dt>
                <dd className="text-base font-semibold">{utilization.total_trips}</dd>
              </div>
              <div>
                <dt className="text-[11px] text-slate-500">Total duration (s)</dt>
                <dd className="text-base font-semibold">{utilization.total_duration_seconds}</dd>
              </div>
            </dl>
          </section>
        ) : null}

        <ReportTable title="Distance by vehicle" rows={distance} empty="No trips in range." header={<thead><tr className="text-left text-[11px] uppercase text-slate-500"><th className="px-3 py-2">Vehicle</th><th className="px-3 py-2">Distance km</th><th className="px-3 py-2">Trips</th><th className="px-3 py-2">Duration s</th></tr></thead>} renderRow={(row: DistanceRow) => (
          <tr key={row.vehicle_id} className="border-t border-slate-100">
            <td className="px-3 py-2 text-xs">{row.registration_number}</td>
            <td className="px-3 py-2 text-xs">{row.distance_km.toFixed(2)}</td>
            <td className="px-3 py-2 text-xs">{row.trips_count}</td>
            <td className="px-3 py-2 text-xs">{row.duration_seconds}</td>
          </tr>
        )} />

        <ReportTable title="Idle time by vehicle" rows={idle} empty="No trips in range." header={<thead><tr className="text-left text-[11px] uppercase text-slate-500"><th className="px-3 py-2">Vehicle</th><th className="px-3 py-2">Idle s</th><th className="px-3 py-2">Moving s</th><th className="px-3 py-2">Distance km</th></tr></thead>} renderRow={(row: IdleRow) => (
          <tr key={row.vehicle_id} className="border-t border-slate-100">
            <td className="px-3 py-2 text-xs">{row.registration_number}</td>
            <td className="px-3 py-2 text-xs">{row.idle_seconds}</td>
            <td className="px-3 py-2 text-xs">{row.moving_seconds}</td>
            <td className="px-3 py-2 text-xs">{row.distance_km.toFixed(2)}</td>
          </tr>
        )} />

        <ReportTable title="Daily movement" rows={daily} empty="No trips in range." header={<thead><tr className="text-left text-[11px] uppercase text-slate-500"><th className="px-3 py-2">Date</th><th className="px-3 py-2">Vehicle</th><th className="px-3 py-2">Distance km</th><th className="px-3 py-2">Trips</th><th className="px-3 py-2">Max speed</th></tr></thead>} renderRow={(row: DailyMovementRow) => (
          <tr key={`${row.report_date}-${row.vehicle_id}`} className="border-t border-slate-100">
            <td className="px-3 py-2 text-xs">{row.report_date}</td>
            <td className="px-3 py-2 text-xs">{row.registration_number}</td>
            <td className="px-3 py-2 text-xs">{row.distance_km.toFixed(2)}</td>
            <td className="px-3 py-2 text-xs">{row.trips_count}</td>
            <td className="px-3 py-2 text-xs">{row.max_speed_kmh?.toFixed(1) ?? "—"}</td>
          </tr>
        )} />

        <ReportTable title="Overspeed events" rows={overspeed} empty="No overspeed alerts." header={<thead><tr className="text-left text-[11px] uppercase text-slate-500"><th className="px-3 py-2">Vehicle</th><th className="px-3 py-2">Occurred</th><th className="px-3 py-2">Speed</th><th className="px-3 py-2">Threshold</th></tr></thead>} renderRow={(row: OverspeedRow) => (
          <tr key={row.alert_id} className="border-t border-slate-100">
            <td className="px-3 py-2 text-xs">{row.registration_number ?? "—"}</td>
            <td className="px-3 py-2 text-xs">{formatDateTime(row.occurred_at)}</td>
            <td className="px-3 py-2 text-xs">{row.speed_kmh?.toFixed(1) ?? "—"}</td>
            <td className="px-3 py-2 text-xs">{row.threshold_kmh?.toFixed(1) ?? "—"}</td>
          </tr>
        )} />

        <ReportTable title="Offline vehicles" rows={offline} empty="No offline vehicles." header={<thead><tr className="text-left text-[11px] uppercase text-slate-500"><th className="px-3 py-2">Vehicle</th><th className="px-3 py-2">Last seen</th><th className="px-3 py-2">Minutes offline</th></tr></thead>} renderRow={(row: OfflineVehicleRow) => (
          <tr key={row.vehicle_id} className="border-t border-slate-100">
            <td className="px-3 py-2 text-xs">{row.registration_number}</td>
            <td className="px-3 py-2 text-xs">{row.last_communication_at ? formatDateTime(row.last_communication_at) : "Never"}</td>
            <td className="px-3 py-2 text-xs">{row.minutes_offline ?? "—"}</td>
          </tr>
        )} />

        <ReportTable title="Device health" rows={health} empty="No health records." header={<thead><tr className="text-left text-[11px] uppercase text-slate-500"><th className="px-3 py-2">IMEI</th><th className="px-3 py-2">Vehicle</th><th className="px-3 py-2">Status</th><th className="px-3 py-2">GPS</th><th className="px-3 py-2">Sats</th><th className="px-3 py-2">Battery</th></tr></thead>} renderRow={(row: DeviceHealthRow) => (
          <tr key={row.device_id} className="border-t border-slate-100">
            <td className="px-3 py-2 text-xs">{row.imei}</td>
            <td className="px-3 py-2 text-xs">{row.registration_number ?? "—"}</td>
            <td className="px-3 py-2 text-xs">{row.online === null ? "—" : row.online ? "Online" : "Offline"}</td>
            <td className="px-3 py-2 text-xs">{row.gps_fix === null ? "—" : row.gps_fix ? "Fix" : "No fix"}</td>
            <td className="px-3 py-2 text-xs">{row.satellites ?? "—"}</td>
            <td className="px-3 py-2 text-xs">{row.battery_voltage?.toFixed(2) ?? "—"}</td>
          </tr>
        )} />
      </main>
    </AppShell>
  );
}

interface ReportTableProps<T> {
  title: string;
  rows: T[];
  empty: string;
  header: React.ReactNode;
  renderRow: (row: T) => React.ReactNode;
}

function ReportTable<T>({ title, rows, empty, header, renderRow }: ReportTableProps<T>) {
  return (
    <section className="mb-6 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="text-sm font-semibold text-slate-800">{title}</h2>
      <div className="mt-3 overflow-x-auto">
        <table className="min-w-full text-sm">
          {header}
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={8} className="px-3 py-4 text-center text-xs text-slate-500">
                  {empty}
                </td>
              </tr>
            ) : (
              rows.map((row) => renderRow(row))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}