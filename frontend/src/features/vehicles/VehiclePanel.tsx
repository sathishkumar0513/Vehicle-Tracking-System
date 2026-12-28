import { Truck, XCircle } from "lucide-react";

import { DetailRow, IdValue } from "@/components/DetailFields";
import {
  FUEL_TYPES,
  VEHICLE_STATUSES,
  formatOdometer,
  fuelTypeLabel,
  vehicleStatusClass,
  vehicleStatusLabel,
  type VehicleFormValues,
} from "@/features/vehicles/presentation";
import type { Vehicle, VehicleCategoryRead } from "@/types/api";
import { formatDateTime } from "@/utils/format";

interface VehiclePanelProps {
  mode: "empty" | "view" | "form";
  vehicle: Vehicle | null;
  isEdit: boolean;
  form: VehicleFormValues | null;
  categories: VehicleCategoryRead[];
  canManage: boolean;
  saving: boolean;
  error: string | null;
  onChange: (patch: Partial<VehicleFormValues>) => void;
  onSubmit: () => void;
  onCancel: () => void;
  onEdit: () => void;
}

const INPUT_CLASS =
  "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-100";

const LABEL_CLASS = "block text-xs font-medium text-slate-700";

function dateValue(value: string | null): string {
  return value ? value.slice(0, 10) : "—";
}

export function VehiclePanel({
  mode,
  vehicle,
  isEdit,
  form,
  categories,
  canManage,
  saving,
  error,
  onChange,
  onSubmit,
  onCancel,
  onEdit,
}: VehiclePanelProps) {
  if (mode === "form" && form) {
    const missingCategory =
      form.category !== "" && !categories.some((category) => category.code === form.category);

    return (
      <section className="flex min-h-0 flex-1 flex-col bg-slate-50">
        <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
          <form
            className="max-w-2xl rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
            onSubmit={(event) => {
              event.preventDefault();
              onSubmit();
            }}
          >
            <h2 className="text-base font-semibold text-slate-900">
              {isEdit ? "Edit vehicle" : "New vehicle"}
            </h2>

            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <label className={LABEL_CLASS}>
                Registration number
                <input
                  type="text"
                  required
                  maxLength={64}
                  value={form.registrationNumber}
                  onChange={(event) => onChange({ registrationNumber: event.target.value })}
                  className={INPUT_CLASS}
                  placeholder="For example: KA01AB1234"
                />
              </label>

              <label className={LABEL_CLASS}>
                Category
                <select
                  value={form.category}
                  onChange={(event) => onChange({ category: event.target.value })}
                  className={INPUT_CLASS}
                >
                  {categories.map((category) => (
                    <option key={category.code} value={category.code}>
                      {category.name}
                    </option>
                  ))}
                  {missingCategory ? (
                    <option value={form.category}>{form.category}</option>
                  ) : null}
                </select>
              </label>

              <label className={LABEL_CLASS}>
                Status
                <select
                  value={form.status}
                  onChange={(event) => onChange({ status: event.target.value })}
                  className={INPUT_CLASS}
                >
                  {VEHICLE_STATUSES.map((status) => (
                    <option key={status} value={status}>
                      {vehicleStatusLabel(status)}
                    </option>
                  ))}
                </select>
              </label>

              <label className={LABEL_CLASS}>
                Fuel type
                <select
                  value={form.fuelType}
                  onChange={(event) => onChange({ fuelType: event.target.value })}
                  className={INPUT_CLASS}
                >
                  <option value="">Not set</option>
                  {FUEL_TYPES.map((fuelType) => (
                    <option key={fuelType} value={fuelType}>
                      {fuelTypeLabel(fuelType)}
                    </option>
                  ))}
                </select>
              </label>

              <label className={LABEL_CLASS}>
                Manufacturer
                <input
                  type="text"
                  maxLength={100}
                  value={form.manufacturer}
                  onChange={(event) => onChange({ manufacturer: event.target.value })}
                  className={INPUT_CLASS}
                  placeholder="For example: Tata Motors"
                />
              </label>

              <label className={LABEL_CLASS}>
                Model
                <input
                  type="text"
                  maxLength={100}
                  value={form.model}
                  onChange={(event) => onChange({ model: event.target.value })}
                  className={INPUT_CLASS}
                  placeholder="For example: Starbus"
                />
              </label>

              <label className={LABEL_CLASS}>
                Year
                <input
                  type="number"
                  min="1900"
                  max="2100"
                  step="1"
                  value={form.year}
                  onChange={(event) => onChange({ year: event.target.value })}
                  className={INPUT_CLASS}
                />
              </label>

              <label className={LABEL_CLASS}>
                Odometer (km)
                <input
                  type="number"
                  min="0"
                  step="any"
                  value={form.odometerKm}
                  onChange={(event) => onChange({ odometerKm: event.target.value })}
                  className={INPUT_CLASS}
                />
              </label>

              <label className={LABEL_CLASS}>
                Chassis number
                <input
                  type="text"
                  maxLength={64}
                  value={form.chassisNumber}
                  onChange={(event) => onChange({ chassisNumber: event.target.value })}
                  className={INPUT_CLASS}
                />
              </label>

              <label className={LABEL_CLASS}>
                Engine number
                <input
                  type="text"
                  maxLength={64}
                  value={form.engineNumber}
                  onChange={(event) => onChange({ engineNumber: event.target.value })}
                  className={INPUT_CLASS}
                />
              </label>

              <label className={LABEL_CLASS}>
                Registration expiry
                <input
                  type="date"
                  value={form.registrationExpiry}
                  onChange={(event) => onChange({ registrationExpiry: event.target.value })}
                  className={INPUT_CLASS}
                />
              </label>

              <label className={LABEL_CLASS}>
                Insurance expiry
                <input
                  type="date"
                  value={form.insuranceExpiry}
                  onChange={(event) => onChange({ insuranceExpiry: event.target.value })}
                  className={INPUT_CLASS}
                />
              </label>

              <label className={LABEL_CLASS}>
                Fitness expiry
                <input
                  type="date"
                  value={form.fitnessExpiry}
                  onChange={(event) => onChange({ fitnessExpiry: event.target.value })}
                  className={INPUT_CLASS}
                />
              </label>
            </div>

            {error ? (
              <p className="mt-3 flex items-start gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                <XCircle size={14} className="mt-0.5 shrink-0" />
                {error}
              </p>
            ) : null}

            <div className="mt-4 flex flex-wrap gap-2">
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Truck size={14} />
                {saving ? "Saving..." : isEdit ? "Save changes" : "Create vehicle"}
              </button>
              <button
                type="button"
                onClick={onCancel}
                disabled={saving}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      </section>
    );
  }

  if (mode === "view" && vehicle) {
    const device = vehicle.assigned_device;
    return (
      <section className="flex min-h-0 flex-1 flex-col bg-slate-50">
        <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
          <div className="max-w-2xl space-y-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${vehicleStatusClass(vehicle.status)}`}
                >
                  {vehicleStatusLabel(vehicle.status)}
                </span>
                <span className="text-xs font-semibold text-slate-700">
                  {vehicle.category_name}
                </span>
              </div>
              <h2 className="mt-2 text-base font-semibold text-slate-900">
                {vehicle.registration_number}
              </h2>
              {vehicle.manufacturer || vehicle.model ? (
                <p className="mt-1 text-xs text-slate-600">
                  {[vehicle.manufacturer, vehicle.model].filter(Boolean).join(" ")}
                </p>
              ) : null}

              <div className="mt-4 space-y-2">
                {canManage ? (
                  <button
                    type="button"
                    onClick={onEdit}
                    className="rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
                  >
                    Edit vehicle
                  </button>
                ) : (
                  <p className="text-xs text-slate-500">
                    Your role can view vehicles but cannot create, edit or archive them.
                  </p>
                )}
                {device ? (
                  <p className="text-xs text-slate-500">
                    Unassign the GPS device before archiving this vehicle.
                  </p>
                ) : null}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-800">Vehicle details</h3>
              <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
                <DetailRow label="Category">{vehicle.category_name}</DetailRow>
                <DetailRow label="Status">{vehicleStatusLabel(vehicle.status)}</DetailRow>
                <DetailRow label="Fuel type">
                  {vehicle.fuel_type ? fuelTypeLabel(vehicle.fuel_type) : "—"}
                </DetailRow>
                <DetailRow label="Year">{vehicle.year ?? "—"}</DetailRow>
                <DetailRow label="Odometer">{formatOdometer(vehicle.odometer_km)}</DetailRow>
                <DetailRow label="Manufacturer">{vehicle.manufacturer ?? "—"}</DetailRow>
                <DetailRow label="Model">{vehicle.model ?? "—"}</DetailRow>
                <DetailRow label="Chassis number">{vehicle.chassis_number ?? "—"}</DetailRow>
                <DetailRow label="Engine number">{vehicle.engine_number ?? "—"}</DetailRow>
                <DetailRow label="Registration expiry">
                  {dateValue(vehicle.registration_expiry)}
                </DetailRow>
                <DetailRow label="Insurance expiry">
                  {dateValue(vehicle.insurance_expiry)}
                </DetailRow>
                <DetailRow label="Fitness expiry">{dateValue(vehicle.fitness_expiry)}</DetailRow>
                <DetailRow label="GPS device">
                  {device ? `${device.imei} · ${device.protocol} · ${device.status}` : "Not assigned"}
                </DetailRow>
                <DetailRow label="Created">{formatDateTime(vehicle.created_at)}</DetailRow>
                <DetailRow label="Updated">{formatDateTime(vehicle.updated_at)}</DetailRow>
                <DetailRow label="Vehicle ID">
                  <IdValue id={vehicle.id} />
                </DetailRow>
              </dl>
            </div>
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="flex min-h-0 flex-1 items-center justify-center bg-slate-50 p-6 text-center text-sm text-slate-500">
      <p>
        {canManage
          ? "Select a vehicle to view or edit it, or create a new vehicle."
          : "Select a vehicle to see its details."}
      </p>
    </section>
  );
}
