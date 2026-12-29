import { useEffect, useState } from "react";
import { Download, Plus, RefreshCw, Save, Trash2, X } from "lucide-react";

import { AppShell } from "@/components/AppShell";
import { Pagination } from "@/components/Pagination";
import {
  createGeofence,
  createReportExport,
  deleteGeofence,
  fetchReportExport,
  downloadReportExport,
  fetchGeofenceEvents,
  fetchAllGeofences,
  fetchAllVehicles,
  updateGeofence,
} from "@/services/api";
import type { GeofenceCreatePayload } from "@/services/api";
import { useAuthStore } from "@/stores/auth";
import type { AlertRead, GeofenceRead, Page, Vehicle } from "@/types/api";
import {
  alertStatusClass,
  alertStatusLabel,
  alertTypeLabel,
  vehicleLabel,
} from "@/features/alerts/presentation";
import { formatDateTime, todayIso, weekAgoIso } from "@/utils/format";

const INPUT_CLASS = "rounded-lg border border-slate-300 px-3 py-2 text-sm";
const EVENTS_PAGE_SIZE = 10;

function parsePolygon(text: string): number[][] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const [lat, lon] = line.split(",").map((v) => Number(v.trim()));
      return [lat, lon];
    });
}

export function GeofencesPage() {
  const permissions = useAuthStore((state) => state.permissions);
  const canExport = permissions.includes("reports.export") && permissions.includes("reports.read");
  const canReadVehicles = permissions.includes("vehicles.read");

  const [items, setItems] = useState<GeofenceRead[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [events, setEvents] = useState<Page<AlertRead> | null>(null);
  const [eventsLoading, setEventsLoading] = useState(false);
  const [eventsError, setEventsError] = useState<string | null>(null);
  const [eventsStatus, setEventsStatus] = useState("");
  const [eventsPage, setEventsPage] = useState(1);
  const [exportStartDate, setExportStartDate] = useState(weekAgoIso);
  const [exportEndDate, setExportEndDate] = useState(todayIso);
  const [exportGeofenceId, setExportGeofenceId] = useState("");
  const [exportVehicleId, setExportVehicleId] = useState("");
  const [exportFormat, setExportFormat] = useState<"csv" | "json">("csv");
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const [shapeType, setShapeType] = useState<"circle" | "polygon">("circle");
  const [name, setName] = useState("");
  const [latitude, setLatitude] = useState("12.9716");
  const [longitude, setLongitude] = useState("77.5946");
  const [radius, setRadius] = useState("500");
  const [polygonText, setPolygonText] = useState("12.97,77.59\n12.98,77.59\n12.98,77.60");

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editShapeType, setEditShapeType] = useState<"circle" | "polygon">("circle");
  const [editName, setEditName] = useState("");
  const [editLatitude, setEditLatitude] = useState("");
  const [editLongitude, setEditLongitude] = useState("");
  const [editRadius, setEditRadius] = useState("");
  const [editPolygonText, setEditPolygonText] = useState("");
  const [editActive, setEditActive] = useState(true);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const all = await fetchAllGeofences();
      setItems(all);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load geofences.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  useEffect(() => {
    if (!canExport || !canReadVehicles) return;
    let cancelled = false;
    fetchAllVehicles()
      .then((all) => {
        if (!cancelled) setVehicles(all);
      })
      .catch(() => {
        if (!cancelled) setExportError("Could not load vehicles.");
      });
    return () => {
      cancelled = true;
    };
  }, [canExport, canReadVehicles]);

  const loadEvents = async () => {
    setEventsLoading(true);
    setEventsError(null);
    try {
      const result = await fetchGeofenceEvents({
        status: eventsStatus || undefined,
        page: eventsPage,
        pageSize: EVENTS_PAGE_SIZE,
      });
      setEvents(result);
    } catch (caught) {
      setEventsError(caught instanceof Error ? caught.message : "Could not load geofence events.");
    } finally {
      setEventsLoading(false);
    }
  };

  useEffect(() => {
    void loadEvents();
  }, [eventsStatus, eventsPage]);

  const handleExportEvents = async () => {
    setExporting(true);
    setExportError(null);
    try {
      const exportJob = await createReportExport({
        report_type: "geofence",
        format: exportFormat,
        start_date: exportStartDate,
        end_date: exportEndDate,
        geofence_id: exportGeofenceId || undefined,
        vehicle_id: exportVehicleId || undefined,
      });
      let finished = exportJob;
      for (let attempt = 0; attempt < 100; attempt += 1) {
        if (finished.status === "completed" || finished.status === "failed") break;
        await new Promise((resolve) => window.setTimeout(resolve, 200));
        finished = await fetchReportExport(finished.id);
      }
      if (finished.status === "failed") {
        setExportError(finished.error || "Could not export geofence events.");
      } else if (finished.download_url) {
        await downloadReportExport(finished.id, `geofence.${finished.format}`);
      }
    } catch (caught) {
      setExportError(caught instanceof Error ? caught.message : "Could not export geofence events.");
    } finally {
      setExporting(false);
    }
  };

  const handleCreate = async () => {
    setError(null);
    try {
      const payload: GeofenceCreatePayload =
        shapeType === "circle"
          ? {
              name: name || "New geofence",
              shape_type: "circle",
              center_latitude: Number(latitude),
              center_longitude: Number(longitude),
              radius_m: Number(radius),
              is_active: true,
            }
          : {
              name: name || "New geofence",
              shape_type: "polygon",
              polygon: parsePolygon(polygonText),
              is_active: true,
            };
      await createGeofence(payload);
      setName("");
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not create geofence.");
    }
  };

  const startEdit = (g: GeofenceRead) => {
    setEditingId(g.id);
    setEditShapeType(g.shape_type === "polygon" ? "polygon" : "circle");
    setEditName(g.name);
    setEditLatitude(g.center_latitude?.toString() ?? "");
    setEditLongitude(g.center_longitude?.toString() ?? "");
    setEditRadius(g.radius_m?.toString() ?? "");
    setEditPolygonText(
      (g.polygon ?? []).map((p) => `${p[0]},${p[1]}`).join("\n")
    );
    setEditActive(g.is_active);
  };

  const handleUpdate = async () => {
    if (!editingId) return;
    setError(null);
    try {
      const payload: GeofenceCreatePayload =
        editShapeType === "circle"
          ? {
              name: editName || "Geofence",
              shape_type: "circle",
              center_latitude: Number(editLatitude),
              center_longitude: Number(editLongitude),
              radius_m: Number(editRadius),
              is_active: editActive,
            }
          : {
              name: editName || "Geofence",
              shape_type: "polygon",
              polygon: parsePolygon(editPolygonText),
              is_active: editActive,
            };
      await updateGeofence(editingId, payload);
      setEditingId(null);
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not update geofence.");
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await deleteGeofence(id);
      await load();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not delete geofence.");
    }
  };

  return (
    <AppShell>
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto p-4 sm:p-6">
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <label className="text-xs font-medium text-slate-700">
            Shape
            <select value={shapeType} onChange={(e) => setShapeType(e.target.value as "circle" | "polygon")} className={`${INPUT_CLASS} mt-1`}>
              <option value="circle">Circle</option>
              <option value="polygon">Polygon</option>
            </select>
          </label>
          <label className="text-xs font-medium text-slate-700">
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} className={`${INPUT_CLASS} mt-1`} />
          </label>
          {shapeType === "circle" ? (
            <>
              <label className="text-xs font-medium text-slate-700">
                Latitude
                <input value={latitude} onChange={(e) => setLatitude(e.target.value)} className={`${INPUT_CLASS} mt-1`} />
              </label>
              <label className="text-xs font-medium text-slate-700">
                Longitude
                <input value={longitude} onChange={(e) => setLongitude(e.target.value)} className={`${INPUT_CLASS} mt-1`} />
              </label>
              <label className="text-xs font-medium text-slate-700">
                Radius (m)
                <input value={radius} onChange={(e) => setRadius(e.target.value)} className={`${INPUT_CLASS} mt-1`} />
              </label>
            </>
          ) : (
            <label className="text-xs font-medium text-slate-700">
              Polygon points (lat,lon per line)
              <textarea value={polygonText} onChange={(e) => setPolygonText(e.target.value)} className={`${INPUT_CLASS} mt-1`} rows={4} />
            </label>
          )}
          <button
            type="button"
            onClick={() => void handleCreate()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-brand-500 px-3 py-2 text-xs font-medium text-white transition hover:bg-brand-600"
          >
            <Plus size={14} />
            Create
          </button>
        </div>

        {error ? <p className="mb-4 text-xs text-rose-700">{error}</p> : null}

        {loading ? <p className="text-xs text-slate-500">Loading...</p> : null}

        <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-800">Geofences</h2>
          <div className="mt-3 overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead>
                <tr className="text-left text-[11px] uppercase text-slate-500">
                  <th className="px-3 py-2">Name</th>
                  <th className="px-3 py-2">Shape</th>
                  <th className="px-3 py-2">Details</th>
                  <th className="px-3 py-2">Active</th>
                  <th className="px-3 py-2">Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-3 py-4 text-center text-xs text-slate-500">
                      No geofences.
                    </td>
                  </tr>
                ) : (
                  items.map((g) => (
                    <tr key={g.id} className="border-t border-slate-100">
                      {editingId === g.id ? (
                        <>
                          <td className="px-3 py-2">
                            <input value={editName} onChange={(e) => setEditName(e.target.value)} className={INPUT_CLASS} />
                          </td>
                          <td className="px-3 py-2">
                            <select value={editShapeType} onChange={(e) => setEditShapeType(e.target.value as "circle" | "polygon")} className={INPUT_CLASS}>
                              <option value="circle">Circle</option>
                              <option value="polygon">Polygon</option>
                            </select>
                          </td>
                          <td className="px-3 py-2">
                            {editShapeType === "circle" ? (
                              <div className="flex gap-2">
                                <input value={editLatitude} onChange={(e) => setEditLatitude(e.target.value)} className={INPUT_CLASS} placeholder="lat" />
                                <input value={editLongitude} onChange={(e) => setEditLongitude(e.target.value)} className={INPUT_CLASS} placeholder="lon" />
                                <input value={editRadius} onChange={(e) => setEditRadius(e.target.value)} className={INPUT_CLASS} placeholder="radius" />
                              </div>
                            ) : (
                              <textarea value={editPolygonText} onChange={(e) => setEditPolygonText(e.target.value)} className={INPUT_CLASS} rows={3} />
                            )}
                          </td>
                          <td className="px-3 py-2">
                            <input type="checkbox" checked={editActive} onChange={(e) => setEditActive(e.target.checked)} />
                          </td>
                          <td className="px-3 py-2">
                            <div className="flex gap-2">
                              <button type="button" onClick={() => void handleUpdate()} className="text-emerald-700">
                                <Save size={14} />
                              </button>
                              <button type="button" onClick={() => setEditingId(null)} className="text-slate-500">
                                <X size={14} />
                              </button>
                            </div>
                          </td>
                        </>
                      ) : (
                        <>
                          <td className="px-3 py-2 text-xs">{g.name}</td>
                          <td className="px-3 py-2 text-xs">{g.shape_type}</td>
                          <td className="px-3 py-2 text-xs">
                            {g.shape_type === "circle"
                              ? `${g.center_latitude?.toFixed(4)}, ${g.center_longitude?.toFixed(4)} / ${g.radius_m}m`
                              : `${g.polygon?.length ?? 0} points`}
                          </td>
                          <td className="px-3 py-2 text-xs">{g.is_active ? "Yes" : "No"}</td>
                          <td className="px-3 py-2 text-xs">
                            <div className="flex gap-2">
                              <button type="button" onClick={() => startEdit(g)} className="text-slate-700">
                                Edit
                              </button>
                              <button type="button" onClick={() => void handleDelete(g.id)} className="text-rose-700">
                                <Trash2 size={14} />
                              </button>
                            </div>
                          </td>
                        </>
                      )}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="mt-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-800">Geofence events</h2>
            <div className="flex items-center gap-2">
              <select
                value={eventsStatus}
                onChange={(e) => {
                  setEventsStatus(e.target.value);
                  setEventsPage(1);
                }}
                className={INPUT_CLASS}
              >
                <option value="">All statuses</option>
                <option value="open">Open</option>
                <option value="acknowledged">Acknowledged</option>
                <option value="resolved">Resolved</option>
              </select>
              <button
                type="button"
                onClick={() => void loadEvents()}
                className="rounded-md p-1 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                title="Reload events"
                aria-label="Reload events"
              >
                <RefreshCw size={14} className={eventsLoading ? "animate-spin" : ""} />
              </button>
            </div>
          </div>
          {eventsError ? <p className="mt-2 text-xs text-rose-700">{eventsError}</p> : null}
          {canExport ? (
            <div className="mt-3 flex flex-wrap items-end gap-2 border-t border-slate-100 pt-3">
              <label className="text-xs font-medium text-slate-700">
                Start date
                <input
                  type="date"
                  value={exportStartDate}
                  onChange={(e) => setExportStartDate(e.target.value)}
                  className={`${INPUT_CLASS} mt-1 block`}
                />
              </label>
              <label className="text-xs font-medium text-slate-700">
                End date
                <input
                  type="date"
                  value={exportEndDate}
                  onChange={(e) => setExportEndDate(e.target.value)}
                  className={`${INPUT_CLASS} mt-1 block`}
                />
              </label>
              <label className="text-xs font-medium text-slate-700">
                Geofence
                <select
                  value={exportGeofenceId}
                  onChange={(e) => setExportGeofenceId(e.target.value)}
                  className={`${INPUT_CLASS} mt-1 block`}
                >
                  <option value="">All geofences</option>
                  {items.map((g) => (
                    <option key={g.id} value={g.id}>
                      {g.name}
                    </option>
                  ))}
                </select>
              </label>
              {canReadVehicles ? (
                <label className="text-xs font-medium text-slate-700">
                  Vehicle
                  <select
                    value={exportVehicleId}
                    onChange={(e) => setExportVehicleId(e.target.value)}
                    className={`${INPUT_CLASS} mt-1 block`}
                  >
                    <option value="">All vehicles</option>
                    {vehicles.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.registration_number}
                      </option>
                    ))}
                  </select>
                </label>
              ) : null}
              <label className="text-xs font-medium text-slate-700">
                Format
                <select
                  value={exportFormat}
                  onChange={(e) => setExportFormat(e.target.value as "csv" | "json")}
                  className={`${INPUT_CLASS} mt-1 block`}
                >
                  <option value="csv">CSV</option>
                  <option value="json">JSON</option>
                </select>
              </label>
              <button
                type="button"
                onClick={() => void handleExportEvents()}
                disabled={exporting}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
              >
                <Download size={14} />
                {exporting ? "Exporting..." : "Export"}
              </button>
            </div>
          ) : null}
          {canExport && exportError ? <p className="mt-2 text-xs text-rose-700">{exportError}</p> : null}
          <div className="mt-3 overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead>
                <tr className="text-left text-[11px] uppercase text-slate-500">
                  <th className="px-3 py-2">Vehicle</th>
                  <th className="px-3 py-2">Type</th>
                  <th className="px-3 py-2">Message</th>
                  <th className="px-3 py-2">Occurred</th>
                  <th className="px-3 py-2">Status</th>
                </tr>
              </thead>
              <tbody>
                {eventsLoading && (events?.items.length ?? 0) === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-3 py-4 text-center text-xs text-slate-500">
                      Loading...
                    </td>
                  </tr>
                ) : (events?.items.length ?? 0) === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-3 py-4 text-center text-xs text-slate-500">
                      No geofence events.
                    </td>
                  </tr>
                ) : (
                  (events?.items ?? []).map((e: AlertRead) => (
                    <tr key={e.id} className="border-t border-slate-100">
                      <td className="px-3 py-2 text-xs">{vehicleLabel(e)}</td>
                      <td className="px-3 py-2 text-xs">{alertTypeLabel(e.alert_type)}</td>
                      <td className="px-3 py-2 text-xs">{e.message}</td>
                      <td className="px-3 py-2 text-xs">{formatDateTime(e.occurred_at)}</td>
                      <td className="px-3 py-2 text-xs">
                        <span className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${alertStatusClass(e.status)}`}>
                          {alertStatusLabel(e.status)}
                        </span>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
          <Pagination
            page={eventsPage}
            pageSize={EVENTS_PAGE_SIZE}
            total={events?.total ?? 0}
            loading={eventsLoading}
            itemLabel="events"
            onPageChange={setEventsPage}
          />
        </section>
      </main>
    </AppShell>
  );
}
