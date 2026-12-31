import { useEffect, useState } from "react";
import { Plus, RefreshCw, Route as RouteIcon, TriangleAlert } from "lucide-react";

import { AppShell } from "@/components/AppShell";
import { MobileDetailBar } from "@/components/MobileDetailBar";
import { useIsMobile } from "@/hooks/useIsMobile";
import { Pagination } from "@/components/Pagination";
import {
  TRIP_STATUSES,
  formatDistance,
  formatDuration,
  tripStatusClass,
  tripStatusLabel,
} from "@/features/trips/presentation";
import { TripDetailPanel } from "@/features/trips/TripDetailPanel";
import {
  assignTrip,
  createTrip,
  fetchActiveVehicles,
  fetchDrivers,
  fetchTripDetail,
  fetchTrips,
} from "@/services/api";
import { useAuthStore } from "@/stores/auth";
import type {
  Driver,
  Page,
  TripAssignPayload,
  TripDetailRead,
  TripRead,
  Vehicle,
} from "@/types/api";
import { formatDateTime, formatSpeed } from "@/utils/format";

const PAGE_SIZE = 25;

const INPUT_CLASS =
  "rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs font-normal normal-case tracking-normal text-slate-700 focus:border-brand-500 focus:outline-none";

function errorMessage(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

function toIso(value: string): string | undefined {
  if (!value) {
    return undefined;
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? undefined : date.toISOString();
}

function toDateTimeLocal(date: Date): string {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}

function emptyManualTripForm() {
  const now = new Date();
  const start = new Date(now.getTime() - 60 * 60 * 1000);
  return {
    vehicleId: "",
    driverId: "",
    startAt: toDateTimeLocal(start),
    endAt: toDateTimeLocal(now),
  };
}

export function TripsPage() {
  const permissions = useAuthStore((state) => state.permissions);
  const canReadVehicles = permissions.includes("vehicles.read");
  const canReadDrivers = permissions.includes("drivers.read");
  const canManage = permissions.includes("trips.manage");

  const [vehicleFilter, setVehicleFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [fromFilter, setFromFilter] = useState("");
  const [toFilter, setToFilter] = useState("");
  const [page, setPage] = useState(1);
  const [list, setList] = useState<Page<TripRead> | null>(null);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [listNonce, setListNonce] = useState(0);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [createForm, setCreateForm] = useState(emptyManualTripForm);
  const [createError, setCreateError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const [selectedTripId, setSelectedTripId] = useState<string | null>(null);
  const [detail, setDetail] = useState<TripDetailRead | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [detailNonce, setDetailNonce] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setListLoading(true);
    setListError(null);
    fetchTrips({
      vehicleId: vehicleFilter,
      status: statusFilter,
      from: toIso(fromFilter),
      to: toIso(toFilter),
      page,
      pageSize: PAGE_SIZE,
    })
      .then((result) => {
        if (cancelled) {
          return;
        }
        const lastPage = Math.max(1, Math.ceil(result.total / PAGE_SIZE));
        if (page > lastPage) {
          setPage(lastPage);
          return;
        }
        setList(result);
        setSelectedTripId((current) =>
          current && result.items.some((trip) => trip.id === current) ? current : null,
        );
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setListError(errorMessage(caught, "Could not load trips."));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setListLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [vehicleFilter, statusFilter, fromFilter, toFilter, page, listNonce]);

  useEffect(() => {
    if (!canReadVehicles) {
      return;
    }
    let cancelled = false;
    fetchActiveVehicles()
      .then((items) => {
        if (!cancelled) {
          setVehicles(items);
        }
      })
      .catch(() => {
        // Vehicle options are optional; trips still load without the filter.
      });
    return () => {
      cancelled = true;
    };
  }, [canReadVehicles]);

  useEffect(() => {
    if (!canManage || !canReadDrivers) {
      return;
    }
    let cancelled = false;
    fetchDrivers({ pageSize: 100 })
      .then((result) => {
        if (!cancelled) {
          setDrivers(result.items);
        }
      })
      .catch(() => {
        // Driver choices stay empty when drivers cannot be loaded.
      });
    return () => {
      cancelled = true;
    };
  }, [canManage, canReadDrivers]);

  useEffect(() => {
    if (showCreate) {
      setDetail(null);
      setDetailError(null);
      setDetailLoading(false);
      return;
    }
    if (!selectedTripId) {
      setDetail(null);
      setDetailError(null);
      setDetailLoading(false);
      return;
    }
    let cancelled = false;
    setDetail(null);
    setDetailError(null);
    setDetailLoading(true);
    fetchTripDetail(selectedTripId)
      .then((trip) => {
        if (!cancelled) {
          setDetail(trip);
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setDetailError(errorMessage(caught, "Could not load trip details."));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setDetailLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedTripId, detailNonce, showCreate]);

  const resetSelection = () => {
    setPage(1);
    setSelectedTripId(null);
  };

  const refresh = () => {
    setListNonce((value) => value + 1);
    if (selectedTripId) {
      setDetailNonce((value) => value + 1);
    }
  };

  const startCreate = () => {
    setShowCreate(true);
    setSelectedTripId(null);
    setCreateError(null);
    setCreateForm(emptyManualTripForm());
  };

  const cancelCreate = () => {
    setShowCreate(false);
    setCreateError(null);
  };

  const submitManualTrip = async () => {
    if (creating) {
      return;
    }
    if (!createForm.vehicleId) {
      setCreateError("Select a vehicle.");
      return;
    }
    const start = toIso(createForm.startAt);
    const end = toIso(createForm.endAt);
    if (!start || !end) {
      setCreateError("Enter a start time and an end time.");
      return;
    }
    if (new Date(end).getTime() <= new Date(start).getTime()) {
      setCreateError("End time must be later than start time.");
      return;
    }
    setCreating(true);
    setCreateError(null);
    try {
      const saved = await createTrip({
        vehicle_id: createForm.vehicleId,
        driver_id: createForm.driverId || null,
        start_time: start,
        end_time: end,
      });
      setShowCreate(false);
      setListNonce((value) => value + 1);
      setSelectedTripId(saved.id);
      setDetailNonce((value) => value + 1);
    } catch (caught) {
      setCreateError(errorMessage(caught, "Could not create the trip."));
    } finally {
      setCreating(false);
    }
  };

  const saveAssignment = async (tripId: string, payload: TripAssignPayload) => {
    await assignTrip(tripId, payload);
    setListNonce((value) => value + 1);
    setDetailNonce((value) => value + 1);
  };

  const total = list?.total ?? 0;
  const items = list?.items ?? [];
  const vehicleOptions = [...vehicles].sort((left, right) =>
    left.registration_number.localeCompare(right.registration_number),
  );
  const activeDrivers = drivers
    .filter((driver) => driver.status === "active")
    .sort((left, right) => left.full_name.localeCompare(right.full_name));
  const isMobile = useIsMobile();
  const detailOpen = showCreate || selectedTripId !== null;
  const closeDetail = () => {
    if (showCreate) {
      cancelCreate();
      return;
    }
    setSelectedTripId(null);
  };

  return (
    <AppShell>
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
        <section
          className={`${isMobile && detailOpen ? "hidden" : "flex"} w-full shrink-0 flex-col border-b border-slate-200 bg-white lg:flex lg:w-[30rem] lg:border-b-0 lg:border-r`}
        >
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <RouteIcon size={15} />
              Trips
            </h2>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                {total}
              </span>
              <button
                type="button"
                onClick={refresh}
                className="rounded-md p-1 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                title="Reload trips and detail"
                aria-label="Reload trips"
              >
                <RefreshCw size={14} className={listLoading ? "animate-spin" : ""} />
              </button>
              {canManage ? (
                <button
                  type="button"
                  onClick={startCreate}
                  className="inline-flex items-center gap-1 rounded-lg bg-brand-500 px-2.5 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
                >
                  <Plus size={13} />
                  New trip
                </button>
              ) : null}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 border-b border-slate-100 px-4 py-3">
            <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Vehicle
              <select
                value={vehicleFilter}
                onChange={(event) => {
                  setVehicleFilter(event.target.value);
                  resetSelection();
                }}
                className={INPUT_CLASS}
              >
                <option value="">All vehicles</option>
                {vehicleOptions.map((vehicle) => (
                  <option key={vehicle.id} value={vehicle.id}>
                    {vehicle.registration_number}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Status
              <select
                value={statusFilter}
                onChange={(event) => {
                  setStatusFilter(event.target.value);
                  resetSelection();
                }}
                className={INPUT_CLASS}
              >
                <option value="">All statuses</option>
                {TRIP_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {tripStatusLabel(status)}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              From
              <input
                type="datetime-local"
                value={fromFilter}
                onChange={(event) => {
                  setFromFilter(event.target.value);
                  resetSelection();
                }}
                className={INPUT_CLASS}
              />
            </label>
            <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              To
              <input
                type="datetime-local"
                value={toFilter}
                onChange={(event) => {
                  setToFilter(event.target.value);
                  resetSelection();
                }}
                className={INPUT_CLASS}
              />
            </label>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            {listError ? (
              <div className="m-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-center">
                <TriangleAlert className="mx-auto text-rose-500" size={18} />
                <p className="mt-1 text-xs text-rose-700">{listError}</p>
                <button
                  type="button"
                  onClick={() => setListNonce((value) => value + 1)}
                  className="mt-2 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
                >
                  Try again
                </button>
              </div>
            ) : listLoading && items.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">Loading trips...</p>
            ) : items.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">
                No trips match these filters.
              </p>
            ) : (
              <ul className="space-y-1.5">
                {items.map((trip) => {
                  const selected = trip.id === selectedTripId;
                  return (
                    <li key={trip.id}>
                      <button
                        type="button"
                        onClick={() => {
                          setShowCreate(false);
                          setSelectedTripId(trip.id);
                        }}
                        className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                          selected
                            ? "border-brand-200 bg-brand-50/60 ring-1 ring-brand-100"
                            : "border-slate-100 hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-xs font-semibold text-slate-800">
                            {trip.registration_number}
                          </span>
                          <span
                            className={`shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${tripStatusClass(trip.status)}`}
                          >
                            {tripStatusLabel(trip.status)}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] text-slate-600">
                          {formatDateTime(trip.start_time)}
                        </p>
                        <p className="mt-1 text-[11px] text-slate-500">
                          {formatDistance(trip.distance_km)} · {formatDuration(trip.duration_seconds)}{" "}
                          · Avg {formatSpeed(trip.avg_speed_kmh)}
                        </p>
                        <p className="mt-1 truncate text-[11px] text-slate-500">
                          {trip.driver_name ? `Driver: ${trip.driver_name}` : "No driver"}
                        </p>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <Pagination
            page={page}
            pageSize={PAGE_SIZE}
            total={total}
            loading={listLoading}
            itemLabel="trips"
            onPageChange={setPage}
          />
        </section>

        <div
          className={`${isMobile && !detailOpen ? "hidden" : "flex"} min-h-0 flex-1 flex-col lg:flex`}
        >
          {isMobile && detailOpen ? (
            <MobileDetailBar title={showCreate ? "New trip" : "Trip"} onBack={closeDetail} />
          ) : null}
          {showCreate ? (
            <section className="flex min-h-0 flex-1 flex-col bg-slate-50">
            <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
              <form
                className="max-w-2xl rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                onSubmit={(event) => {
                  event.preventDefault();
                  void submitManualTrip();
                }}
              >
                <h2 className="text-base font-semibold text-slate-900">New manual trip</h2>
                <p className="mt-1 text-xs text-slate-500">
                  Record a completed trip with a vehicle, an optional driver, and start and end
                  times.
                </p>
                <div className="mt-4 grid gap-3 sm:grid-cols-2">
                  <label className="block text-xs font-medium text-slate-700">
                    Vehicle
                    <select
                      required
                      value={createForm.vehicleId}
                      onChange={(event) =>
                        setCreateForm((current) => ({ ...current, vehicleId: event.target.value }))
                      }
                      className={`${INPUT_CLASS} mt-1 w-full py-2 text-sm`}
                    >
                      <option value="">Select a vehicle</option>
                      {vehicleOptions.map((vehicle) => (
                        <option key={vehicle.id} value={vehicle.id}>
                          {vehicle.registration_number}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block text-xs font-medium text-slate-700">
                    Driver (optional)
                    <select
                      value={createForm.driverId}
                      onChange={(event) =>
                        setCreateForm((current) => ({ ...current, driverId: event.target.value }))
                      }
                      className={`${INPUT_CLASS} mt-1 w-full py-2 text-sm`}
                    >
                      <option value="">No driver</option>
                      {activeDrivers.map((driver) => (
                        <option key={driver.id} value={driver.id}>
                          {driver.full_name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block text-xs font-medium text-slate-700">
                    Start time
                    <input
                      type="datetime-local"
                      required
                      value={createForm.startAt}
                      onChange={(event) =>
                        setCreateForm((current) => ({ ...current, startAt: event.target.value }))
                      }
                      className={`${INPUT_CLASS} mt-1 w-full py-2 text-sm`}
                    />
                  </label>
                  <label className="block text-xs font-medium text-slate-700">
                    End time
                    <input
                      type="datetime-local"
                      required
                      value={createForm.endAt}
                      onChange={(event) =>
                        setCreateForm((current) => ({ ...current, endAt: event.target.value }))
                      }
                      className={`${INPUT_CLASS} mt-1 w-full py-2 text-sm`}
                    />
                  </label>
                </div>

                {createError ? (
                  <p className="mt-3 flex items-start gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                    <TriangleAlert size={14} className="mt-0.5 shrink-0" />
                    {createError}
                  </p>
                ) : null}

                <div className="mt-4 flex flex-wrap gap-2">
                  <button
                    type="submit"
                    disabled={creating}
                    className="rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {creating ? "Saving..." : "Create trip"}
                  </button>
                  <button
                    type="button"
                    onClick={cancelCreate}
                    disabled={creating}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            </div>
          </section>
        ) : (
          <TripDetailPanel
            trip={detail}
            loading={detailLoading}
            error={detailError}
            onRetry={() => setDetailNonce((value) => value + 1)}
            canManage={canManage}
            vehicles={vehicleOptions}
            drivers={drivers}
            onSaveAssignment={saveAssignment}
          />
        )}
        </div>
      </main>
    </AppShell>
  );
}
