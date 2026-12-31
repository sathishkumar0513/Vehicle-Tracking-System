import { useEffect, useState } from "react";
import { TriangleAlert } from "lucide-react";

import { DetailRow, IdValue, formatFieldValue } from "@/components/DetailFields";
import {
  formatDistance,
  formatDuration,
  tripEventLabel,
  tripStatusClass,
  tripStatusLabel,
} from "@/features/trips/presentation";
import { TripMap } from "@/features/trips/TripMap";
import type { Driver, TripAssignPayload, TripDetailRead, Vehicle } from "@/types/api";
import { formatDateTime, formatSpeed } from "@/utils/format";

const INPUT_CLASS =
  "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-100";

interface TripDetailPanelProps {
  trip: TripDetailRead | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  canManage: boolean;
  vehicles: Vehicle[];
  drivers: Driver[];
  onSaveAssignment: (tripId: string, payload: TripAssignPayload) => Promise<void>;
}

function errorMessage(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

export function TripDetailPanel({
  trip,
  loading,
  error,
  onRetry,
  canManage,
  vehicles,
  drivers,
  onSaveAssignment,
}: TripDetailPanelProps) {
  const [vehicleChoice, setVehicleChoice] = useState("");
  const [driverChoice, setDriverChoice] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => {
    setVehicleChoice(trip?.vehicle_id ?? "");
    setDriverChoice(trip?.driver_id ?? "");
    setSaveError(null);
  }, [trip?.id, trip?.vehicle_id, trip?.driver_id]);

  const saveAssignment = async () => {
    if (!trip || saving || !vehicleChoice) {
      return;
    }
    setSaving(true);
    setSaveError(null);
    try {
      await onSaveAssignment(trip.id, {
        vehicle_id: vehicleChoice,
        driver_id: driverChoice || null,
      });
    } catch (caught) {
      setSaveError(errorMessage(caught, "Could not save the trip assignment."));
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <section className="flex min-h-0 flex-1 items-center justify-center bg-slate-50 p-6 text-sm text-slate-500">
        Loading trip details...
      </section>
    );
  }

  if (error) {
    return (
      <section className="flex min-h-0 flex-1 items-center justify-center bg-slate-50 p-6">
        <div className="max-w-sm rounded-xl border border-slate-200 bg-white p-5 text-center shadow-sm">
          <TriangleAlert className="mx-auto text-amber-500" size={22} />
          <p className="mt-2 text-sm font-medium text-slate-800">Could not load trip details</p>
          <p className="mt-1 text-xs text-slate-600">{error}</p>
          <button
            type="button"
            onClick={onRetry}
            className="mt-3 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
          >
            Try again
          </button>
        </div>
      </section>
    );
  }

  if (!trip) {
    return (
      <section className="flex min-h-0 flex-1 items-center justify-center bg-slate-50 p-6 text-center text-sm text-slate-500">
        <p>Select a trip to see its route details.</p>
      </section>
    );
  }

  const hasVehicleInOptions = vehicles.some((vehicle) => vehicle.id === trip.vehicle_id);
  const hasDriverInOptions = drivers.some((driver) => driver.id === trip.driver_id);
  const sortedDrivers = [...drivers].sort((left, right) =>
    left.full_name.localeCompare(right.full_name),
  );

  return (
    <section className="flex min-h-0 flex-1 flex-col bg-slate-50">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4 sm:p-5">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${tripStatusClass(trip.status)}`}
            >
              {tripStatusLabel(trip.status)}
            </span>
            <span className="text-xs font-semibold text-slate-700">{trip.registration_number}</span>
            {trip.driver_name ? (
              <span className="text-xs text-slate-600">· {trip.driver_name}</span>
            ) : null}
          </div>
          <h2 className="mt-2 text-base font-semibold text-slate-900">
            {formatDateTime(trip.start_time)}
            {trip.end_time ? ` to ${formatDateTime(trip.end_time)}` : " (in progress)"}
          </h2>
          {trip.start_address ? (
            <p className="mt-1 text-xs text-slate-600">Start: {trip.start_address}</p>
          ) : null}
          {trip.end_address ? (
            <p className="mt-0.5 text-xs text-slate-600">End: {trip.end_address}</p>
          ) : null}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-800">Trip assignment</h3>
          <p className="mt-1 text-xs text-slate-600">
            {trip.registration_number} · {trip.driver_name ?? "No driver"}
          </p>
          {canManage ? (
            <div className="mt-3 space-y-2">
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block text-xs font-medium text-slate-700">
                  Vehicle
                  <select
                    value={vehicleChoice}
                    onChange={(event) => setVehicleChoice(event.target.value)}
                    className={INPUT_CLASS}
                  >
                    <option value="">Select a vehicle</option>
                    {vehicles.map((vehicle) => (
                      <option key={vehicle.id} value={vehicle.id}>
                        {vehicle.registration_number}
                      </option>
                    ))}
                    {!hasVehicleInOptions && trip.vehicle_id ? (
                      <option value={trip.vehicle_id}>{trip.registration_number}</option>
                    ) : null}
                  </select>
                </label>
                <label className="block text-xs font-medium text-slate-700">
                  Driver
                  <select
                    value={driverChoice}
                    onChange={(event) => setDriverChoice(event.target.value)}
                    className={INPUT_CLASS}
                  >
                    <option value="">No driver</option>
                    {sortedDrivers.map((driver) => (
                      <option key={driver.id} value={driver.id}>
                        {driver.full_name}
                        {driver.status !== "active" ? " (inactive)" : ""}
                      </option>
                    ))}
                    {!hasDriverInOptions && trip.driver_id ? (
                      <option value={trip.driver_id}>{trip.driver_name ?? "Current driver"}</option>
                    ) : null}
                  </select>
                </label>
              </div>
              {saveError ? <p className="text-xs text-rose-700">{saveError}</p> : null}
              <button
                type="button"
                onClick={() => void saveAssignment()}
                disabled={saving || !vehicleChoice}
                className="rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {saving ? "Saving..." : "Save assignment"}
              </button>
            </div>
          ) : (
            <p className="mt-2 text-xs text-slate-500">
              Your role can view trips but cannot change the assignment.
            </p>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-800">Trip summary</h3>
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
            <DetailRow label="Vehicle">{trip.registration_number}</DetailRow>
            <DetailRow label="Driver">{trip.driver_name ?? "—"}</DetailRow>
            <DetailRow label="Distance">{formatDistance(trip.distance_km)}</DetailRow>
            <DetailRow label="Duration">{formatDuration(trip.duration_seconds)}</DetailRow>
            <DetailRow label="Moving time">{formatDuration(trip.moving_seconds)}</DetailRow>
            <DetailRow label="Stoppage time">{formatDuration(trip.stoppage_seconds)}</DetailRow>
            <DetailRow label="Average speed">{formatSpeed(trip.avg_speed_kmh)}</DetailRow>
            <DetailRow label="Maximum speed">{formatSpeed(trip.max_speed_kmh)}</DetailRow>
            <DetailRow label="Device">
              {trip.device_id ? <IdValue id={trip.device_id} /> : "—"}
            </DetailRow>
            <DetailRow label="Trip ID">
              <IdValue id={trip.id} />
            </DetailRow>
          </dl>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-800">Route</h3>
            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
              {trip.points.length} points
            </span>
          </div>
          {trip.points.length === 0 ? (
            <p className="mt-2 text-xs text-slate-500">No points recorded for this trip.</p>
          ) : (
            <div className="mt-3 h-64 overflow-hidden rounded-lg border border-slate-200 sm:h-72">
              <TripMap points={trip.points} />
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-800">Events</h3>
            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
              {trip.events.length}
            </span>
          </div>
          {trip.events.length === 0 ? (
            <p className="mt-2 text-xs text-slate-500">No events recorded for this trip.</p>
          ) : (
            <ul className="mt-3 space-y-1.5">
              {trip.events.map((event) => {
                const detailEntries = Object.entries(event.details);
                return (
                  <li
                    key={event.id}
                    className="rounded-lg border border-slate-100 bg-slate-50/60 px-3 py-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-800">
                        {tripEventLabel(event.event_type)}
                      </span>
                      <span className="text-[11px] text-slate-500">
                        {formatDateTime(event.occurred_at)}
                      </span>
                    </div>
                    {detailEntries.length > 0 ? (
                      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-slate-600">
                        {detailEntries.map(([key, value]) => (
                          <span key={key} className="break-all">
                            {key}: {formatFieldValue(value)}
                          </span>
                        ))}
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}
