import { useEffect, useState } from "react";
import { Cpu, XCircle } from "lucide-react";

import { DetailRow, IdValue } from "@/components/DetailFields";
import {
  DEVICE_PROTOCOLS,
  DEVICE_STATUSES,
  deviceStatusClass,
  deviceStatusLabel,
  formatBattery,
  formatBool,
  protocolLabel,
  type DeviceFormValues,
} from "@/features/devices/presentation";
import type {
  Device,
  DeviceAssignmentRead,
  DeviceHealthResponse,
  Vehicle,
} from "@/types/api";
import { formatDateTime } from "@/utils/format";

interface DevicePanelProps {
  mode: "empty" | "view" | "form";
  device: Device | null;
  isEdit: boolean;
  form: DeviceFormValues | null;
  canManage: boolean;
  canAssign: boolean;
  assignableVehicles: Vehicle[];
  saving: boolean;
  error: string | null;
  assigning: boolean;
  assignmentError: string | null;
  assignments: DeviceAssignmentRead[];
  assignmentsLoading: boolean;
  assignmentsError: string | null;
  health: DeviceHealthResponse | null;
  healthLoading: boolean;
  healthError: string | null;
  onChange: (patch: Partial<DeviceFormValues>) => void;
  onSubmit: () => void;
  onCancel: () => void;
  onEdit: () => void;
  onAssign: (vehicleId: string) => void;
  onUnassign: () => void;
}

const INPUT_CLASS =
  "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-100";

const LABEL_CLASS = "block text-xs font-medium text-slate-700";

export function DevicePanel({
  mode,
  device,
  isEdit,
  form,
  canManage,
  canAssign,
  assignableVehicles,
  saving,
  error,
  assigning,
  assignmentError,
  assignments,
  assignmentsLoading,
  assignmentsError,
  health,
  healthLoading,
  healthError,
  onChange,
  onSubmit,
  onCancel,
  onEdit,
  onAssign,
  onUnassign,
}: DevicePanelProps) {
  const [vehicleChoice, setVehicleChoice] = useState("");
  const [confirmUnassign, setConfirmUnassign] = useState(false);

  useEffect(() => {
    setVehicleChoice("");
    setConfirmUnassign(false);
  }, [device?.id]);

  if (mode === "form" && form) {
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
              {isEdit ? "Edit device" : "Register device"}
            </h2>

            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <label className={LABEL_CLASS}>
                IMEI (15 digits)
                <input
                  type="text"
                  required
                  maxLength={32}
                  value={form.imei}
                  onChange={(event) => onChange({ imei: event.target.value })}
                  readOnly={isEdit}
                  className={`${INPUT_CLASS} ${isEdit ? "bg-slate-50 text-slate-500" : ""}`}
                  placeholder="For example: 123456789012345"
                />
                {isEdit ? (
                  <span className="mt-1 block text-[11px] font-normal text-slate-500">
                    IMEI cannot be changed after registration.
                  </span>
                ) : null}
              </label>

              <label className={LABEL_CLASS}>
                Protocol
                <select
                  value={form.protocol}
                  onChange={(event) => onChange({ protocol: event.target.value })}
                  className={INPUT_CLASS}
                >
                  {DEVICE_PROTOCOLS.map((protocol) => (
                    <option key={protocol} value={protocol}>
                      {protocolLabel(protocol)}
                    </option>
                  ))}
                </select>
              </label>

              <label className={LABEL_CLASS}>
                Status
                <select
                  value={form.status}
                  onChange={(event) => onChange({ status: event.target.value })}
                  className={INPUT_CLASS}
                >
                  {DEVICE_STATUSES.map((status) => (
                    <option key={status} value={status}>
                      {deviceStatusLabel(status)}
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
                  placeholder="For example: Teltonika"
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
                  placeholder="For example: FMB920"
                />
              </label>

              <label className={LABEL_CLASS}>
                Firmware version
                <input
                  type="text"
                  maxLength={50}
                  value={form.firmwareVersion}
                  onChange={(event) => onChange({ firmwareVersion: event.target.value })}
                  className={INPUT_CLASS}
                />
              </label>

              <label className={LABEL_CLASS}>
                SIM number
                <input
                  type="text"
                  maxLength={32}
                  value={form.simNumber}
                  onChange={(event) => onChange({ simNumber: event.target.value })}
                  className={INPUT_CLASS}
                />
              </label>

              <label className={LABEL_CLASS}>
                SIM operator
                <input
                  type="text"
                  maxLength={60}
                  value={form.simOperator}
                  onChange={(event) => onChange({ simOperator: event.target.value })}
                  className={INPUT_CLASS}
                  placeholder="For example: Jio"
                />
              </label>

              <label className={LABEL_CLASS}>
                APN
                <input
                  type="text"
                  maxLength={100}
                  value={form.apn}
                  onChange={(event) => onChange({ apn: event.target.value })}
                  className={INPUT_CLASS}
                  placeholder="For example: internet"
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
                <Cpu size={14} />
                {saving ? "Saving..." : isEdit ? "Save changes" : "Register device"}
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

  if (mode === "view" && device) {
    const assigned = device.assigned_vehicle;
    const latest = health?.latest ?? null;

    return (
      <section className="flex min-h-0 flex-1 flex-col bg-slate-50">
        <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
          <div className="max-w-2xl space-y-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${deviceStatusClass(device.status)}`}
                >
                  {deviceStatusLabel(device.status)}
                </span>
                <span className="text-xs font-semibold text-slate-700">
                  {protocolLabel(device.protocol)}
                </span>
              </div>
              <h2 className="mt-2 text-base font-semibold text-slate-900">{device.imei}</h2>
              {device.manufacturer || device.model ? (
                <p className="mt-1 text-xs text-slate-600">
                  {[device.manufacturer, device.model].filter(Boolean).join(" ")}
                </p>
              ) : null}

              <div className="mt-4 space-y-2">
                {!canManage && !canAssign ? (
                  <p className="text-xs text-slate-500">
                    Your role can view GPS devices but cannot register, edit, assign or unassign
                    them.
                  </p>
                ) : null}

                {canManage ? (
                  <button
                    type="button"
                    onClick={onEdit}
                    className="rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
                  >
                    Edit device
                  </button>
                ) : canAssign ? (
                  <p className="text-xs text-slate-500">
                    Your role can view GPS devices but cannot register or edit them.
                  </p>
                ) : null}

                {canAssign ? (
                  assigned ? (
                    confirmUnassign ? (
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-xs text-slate-600">
                          Unassign this device from {assigned.registration_number}?
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            setConfirmUnassign(false);
                            onUnassign();
                          }}
                          disabled={assigning}
                          className="rounded-md bg-rose-600 px-2 py-1 text-[11px] font-medium text-white transition hover:bg-rose-700 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {assigning ? "Unassigning..." : "Confirm unassign"}
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmUnassign(false)}
                          disabled={assigning}
                          className="rounded-md border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-600 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmUnassign(true)}
                        className="rounded-lg border border-rose-200 px-3 py-1.5 text-xs font-medium text-rose-700 transition hover:bg-rose-50"
                      >
                        Unassign device
                      </button>
                    )
                  ) : device.status !== "active" ? (
                    <p className="text-xs text-slate-500">
                      Only active devices can be assigned to a vehicle.
                    </p>
                  ) : (
                    <div className="flex flex-wrap items-end gap-2">
                      <label className="text-xs font-medium text-slate-700">
                        Assign to vehicle
                        <select
                          value={vehicleChoice}
                          onChange={(event) => setVehicleChoice(event.target.value)}
                          disabled={assigning || assignableVehicles.length === 0}
                          className="mt-1 block rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-900 outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-100 disabled:bg-slate-50"
                        >
                          <option value="">
                            {assignableVehicles.length === 0
                              ? "No active vehicles without a device"
                              : "Select a vehicle"}
                          </option>
                          {assignableVehicles.map((vehicle) => (
                            <option key={vehicle.id} value={vehicle.id}>
                              {vehicle.registration_number}
                            </option>
                          ))}
                        </select>
                      </label>
                      <button
                        type="button"
                        onClick={() => {
                          if (vehicleChoice) {
                            onAssign(vehicleChoice);
                          }
                        }}
                        disabled={!vehicleChoice || assigning}
                        className="rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {assigning ? "Assigning..." : "Assign device"}
                      </button>
                    </div>
                  )
                ) : canManage ? (
                  <p className="text-xs text-slate-500">
                    Your role can view GPS devices but cannot assign or unassign them.
                  </p>
                ) : null}

                {assignmentError ? (
                  <p className="flex items-start gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                    <XCircle size={14} className="mt-0.5 shrink-0" />
                    {assignmentError}
                  </p>
                ) : null}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-800">Device details</h3>
              <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
                <DetailRow label="Protocol">{protocolLabel(device.protocol)}</DetailRow>
                <DetailRow label="Status">{deviceStatusLabel(device.status)}</DetailRow>
                <DetailRow label="Manufacturer">{device.manufacturer ?? "—"}</DetailRow>
                <DetailRow label="Model">{device.model ?? "—"}</DetailRow>
                <DetailRow label="Firmware version">{device.firmware_version ?? "—"}</DetailRow>
                <DetailRow label="SIM number">{device.sim_number ?? "—"}</DetailRow>
                <DetailRow label="SIM operator">{device.sim_operator ?? "—"}</DetailRow>
                <DetailRow label="APN">{device.apn ?? "—"}</DetailRow>
                <DetailRow label="Traccar linked">
                  {device.traccar_registered ? "Yes" : "No"}
                </DetailRow>
                <DetailRow label="Last communication">
                  {device.last_communication_at
                    ? formatDateTime(device.last_communication_at)
                    : "Never"}
                </DetailRow>
                <DetailRow label="Assigned vehicle">
                  {assigned ? assigned.registration_number : "Not assigned"}
                </DetailRow>
                <DetailRow label="Assigned at">
                  {device.assigned_at ? formatDateTime(device.assigned_at) : "—"}
                </DetailRow>
                <DetailRow label="Created">{formatDateTime(device.created_at)}</DetailRow>
                <DetailRow label="Updated">{formatDateTime(device.updated_at)}</DetailRow>
                <DetailRow label="Device ID">
                  <IdValue id={device.id} />
                </DetailRow>
              </dl>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-slate-800">Assignment history</h3>
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                  {assignments.length}
                </span>
              </div>
              {assignmentsError ? (
                <p className="mt-2 text-xs text-rose-700">{assignmentsError}</p>
              ) : assignmentsLoading ? (
                <p className="mt-2 text-xs text-slate-500">Loading assignment history...</p>
              ) : assignments.length === 0 ? (
                <p className="mt-2 text-xs text-slate-500">
                  This device has not been assigned to a vehicle yet.
                </p>
              ) : (
                <ul className="mt-3 space-y-1.5">
                  {assignments.map((assignment) => (
                    <li
                      key={assignment.id}
                      className="rounded-lg border border-slate-100 bg-slate-50/60 px-3 py-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-slate-800">
                          {assignment.vehicle_registration_number}
                        </span>
                        <span
                          className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                            assignment.is_active
                              ? "bg-emerald-100 text-emerald-800"
                              : "bg-slate-100 text-slate-600"
                          }`}
                        >
                          {assignment.is_active ? "Active" : "Ended"}
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] text-slate-500">
                        Assigned {formatDateTime(assignment.assigned_at)}
                        {assignment.unassigned_at
                          ? ` · Unassigned ${formatDateTime(assignment.unassigned_at)}`
                          : ""}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-800">Device health</h3>
              {healthError ? (
                <p className="mt-2 text-xs text-rose-700">{healthError}</p>
              ) : healthLoading ? (
                <p className="mt-2 text-xs text-slate-500">Loading device health...</p>
              ) : !latest ? (
                <p className="mt-2 text-xs text-slate-500">
                  No health data recorded for this device yet.
                </p>
              ) : (
                <>
                  <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
                    <DetailRow label="Online">{formatBool(latest.online)}</DetailRow>
                    <DetailRow label="GPS fix">{formatBool(latest.gps_fix)}</DetailRow>
                    <DetailRow label="External power">
                      {formatBool(latest.external_power)}
                    </DetailRow>
                    <DetailRow label="Battery">{formatBattery(latest.battery_voltage)}</DetailRow>
                    <DetailRow label="Satellites">{latest.satellites ?? "—"}</DetailRow>
                    <DetailRow label="Signal">{latest.signal_strength ?? "—"}</DetailRow>
                    <DetailRow label="Recorded">
                      {formatDateTime(latest.recorded_at)}
                    </DetailRow>
                    <DetailRow label="Last communication">
                      {latest.last_communication_at
                        ? formatDateTime(latest.last_communication_at)
                        : "—"}
                    </DetailRow>
                  </dl>
                  {health && health.recent.length > 1 ? (
                    <div className="mt-4 border-t border-slate-100 pt-3">
                      <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                        Recent readings
                      </h4>
                      <ul className="mt-2 space-y-1 text-[11px] text-slate-600">
                        {health.recent.slice(1).map((reading) => (
                          <li key={reading.recorded_at} className="flex flex-wrap gap-x-3">
                            <span>{formatDateTime(reading.recorded_at)}</span>
                            <span>Online: {formatBool(reading.online)}</span>
                            <span>Battery: {formatBattery(reading.battery_voltage)}</span>
                            <span>Satellites: {reading.satellites ?? "—"}</span>
                            <span>Signal: {reading.signal_strength ?? "—"}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </>
              )}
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
          ? "Select a device to view or edit it, or register a new device."
          : "Select a device to see its details."}
      </p>
    </section>
  );
}
