import { useEffect, useState } from "react";
import { Plus, RefreshCw, TriangleAlert, User } from "lucide-react";

import { AppShell } from "@/components/AppShell";
import { MobileDetailBar } from "@/components/MobileDetailBar";
import { useIsMobile } from "@/hooks/useIsMobile";
import { DetailRow } from "@/components/DetailFields";
import {
  DRIVER_STATUSES,
  defaultDriverForm,
  driverFormFrom,
  driverStatusClass,
  driverStatusLabel,
  type DriverFormValues,
} from "@/features/drivers/presentation";
import {
  archiveDriver,
  assignDriver,
  createDriver,
  fetchActiveVehicles,
  fetchDrivers,
  unassignDriver,
  updateDriver,
} from "@/services/api";
import { useAuthStore } from "@/stores/auth";
import type { Driver, Vehicle } from "@/types/api";
import { formatDateTime } from "@/utils/format";

const INPUT_CLASS =
  "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-100 disabled:bg-slate-100 disabled:text-slate-500";

const LABEL_CLASS = "block text-xs font-medium text-slate-700";

function errorMessage(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

export function DriversPage() {
  const permissions = useAuthStore((state) => state.permissions);
  const canManage = permissions.includes("drivers.manage");
  const canAssign = permissions.includes("drivers.assign");
  const canReadVehicles = permissions.includes("vehicles.read");

  const [drivers, setDrivers] = useState<Driver[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [form, setForm] = useState<DriverFormValues | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [removing, setRemoving] = useState(false);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [assignChoice, setAssignChoice] = useState("");
  const [assigning, setAssigning] = useState(false);
  const [assignError, setAssignError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchDrivers({ search: search.trim() || undefined, pageSize: 100 })
      .then((page) => {
        if (!cancelled) setDrivers(page.items);
      })
      .catch((caught) => {
        if (!cancelled) setError(errorMessage(caught, "Could not load drivers."));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [nonce, search]);

  const selected = drivers.find((driver) => driver.id === selectedId) ?? null;

  useEffect(() => {
    if (!canAssign || !canReadVehicles) {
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
        // Vehicle choices stay empty when vehicles cannot be loaded.
      });
    return () => {
      cancelled = true;
    };
  }, [canAssign, canReadVehicles]);

  useEffect(() => {
    setAssignError(null);
    const current = drivers.find((driver) => driver.id === selectedId);
    setAssignChoice(current?.vehicle_id ?? "");
  }, [selectedId, drivers]);

  const startCreate = () => {
    setSelectedId(null);
    setEditingId(null);
    setFormError(null);
    setForm(defaultDriverForm());
  };

  const startEdit = (driver: Driver) => {
    setSelectedId(driver.id);
    setFormError(null);
    setEditingId(driver.id);
    setForm(driverFormFrom(driver));
  };

  const cancelForm = () => {
    setForm(null);
    setEditingId(null);
    setFormError(null);
  };

  const submit = async () => {
    if (!form || saving) return;
    if (form.fullName.trim().length < 2) {
      setFormError("Full name must be at least 2 characters.");
      return;
    }
    setSaving(true);
    setFormError(null);
    try {
      const payload = {
        full_name: form.fullName.trim(),
        phone: form.phone.trim() || null,
        license_number: form.licenseNumber.trim() || null,
        license_expiry: form.licenseExpiry || null,
        status: form.status,
        notes: form.notes.trim() || null,
      };
      if (editingId) {
        await updateDriver(editingId, payload);
      } else {
        await createDriver(payload);
      }
      setForm(null);
      setEditingId(null);
      setNonce((value) => value + 1);
    } catch (caught) {
      setFormError(errorMessage(caught, "Could not save the driver."));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (driver: Driver) => {
    if (removing) return;
    setRemoving(true);
    try {
      await archiveDriver(driver.id);
      if (selectedId === driver.id) setSelectedId(null);
      setNonce((value) => value + 1);
    } catch (caught) {
      setError(errorMessage(caught, "Could not archive the driver."));
    } finally {
      setRemoving(false);
    }
  };

  const assignVehicle = async () => {
    if (!selected || !assignChoice || assigning) return;
    setAssigning(true);
    setAssignError(null);
    try {
      await assignDriver(selected.id, assignChoice);
      setNonce((value) => value + 1);
    } catch (caught) {
      setAssignError(errorMessage(caught, "Could not assign the vehicle."));
    } finally {
      setAssigning(false);
    }
  };

  const unassignVehicle = async () => {
    if (!selected || assigning) return;
    setAssigning(true);
    setAssignError(null);
    try {
      await unassignDriver(selected.id);
      setNonce((value) => value + 1);
    } catch (caught) {
      setAssignError(errorMessage(caught, "Could not unassign the vehicle."));
    } finally {
      setAssigning(false);
    }
  };

  const vehicleOptions = [...vehicles].sort((left, right) =>
    left.registration_number.localeCompare(right.registration_number),
  );
  const showCurrentVehicleOption =
    selected?.vehicle_id !== null &&
    selected?.vehicle_id !== undefined &&
    !vehicleOptions.some((vehicle) => vehicle.id === selected.vehicle_id);
  const isMobile = useIsMobile();
  const detailOpen = form !== null || selected !== null;
  const closeDetail = () => {
    if (form) {
      cancelForm();
      setSelectedId(null);
      return;
    }
    setSelectedId(null);
  };

  return (
    <AppShell>
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
        <section
          className={`${isMobile && detailOpen ? "hidden" : "flex"} w-full shrink-0 flex-col border-b border-slate-200 bg-white lg:flex lg:w-[30rem] lg:border-b-0 lg:border-r`}
        >
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <User size={15} />
              Drivers
            </h2>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                {drivers.length}
              </span>
              <button
                type="button"
                onClick={() => setNonce((value) => value + 1)}
                className="rounded-md p-1 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                aria-label="Reload drivers"
              >
                <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
              </button>
              {canManage ? (
                <button
                  type="button"
                  onClick={startCreate}
                  className="inline-flex items-center gap-1 rounded-lg bg-brand-500 px-2.5 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
                >
                  <Plus size={13} />
                  Add driver
                </button>
              ) : null}
            </div>
          </div>

          <div className="border-b border-slate-100 px-4 py-3">
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs focus:border-brand-500 focus:outline-none"
              placeholder="Search name, phone, license or vehicle"
              aria-label="Search drivers"
            />
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            {error ? (
              <div className="m-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-center">
                <TriangleAlert className="mx-auto text-rose-500" size={18} />
                <p className="mt-1 text-xs text-rose-700">{error}</p>
              </div>
            ) : loading && drivers.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">Loading drivers...</p>
            ) : drivers.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">
                {canManage ? "No drivers yet. Use Add driver." : "No drivers yet."}
              </p>
            ) : (
              <ul className="space-y-1.5">
                {drivers.map((driver) => {
                  const selected = driver.id === selectedId;
                  return (
                    <li key={driver.id}>
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedId(driver.id);
                          setForm(null);
                          setEditingId(null);
                        }}
                        className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                          selected
                            ? "border-brand-200 bg-brand-50/60 ring-1 ring-brand-100"
                            : "border-slate-100 hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-xs font-semibold text-slate-800">
                            {driver.full_name}
                          </span>
                          <span
                            className={`shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${driverStatusClass(driver.status)}`}
                          >
                            {driverStatusLabel(driver.status)}
                          </span>
                        </div>
                        <p className="mt-1 truncate text-[11px] text-slate-600">
                          {driver.license_number || "No license"} · {driver.phone || "No phone"}
                        </p>
                        <p className="mt-1 truncate text-[11px] text-slate-500">
                          {driver.vehicle_registration_number
                            ? `Vehicle ${driver.vehicle_registration_number}`
                            : "No vehicle"}
                        </p>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </section>

        <section
          className={`${isMobile && !detailOpen ? "hidden" : "flex"} min-h-0 flex-1 flex-col bg-slate-50 lg:flex`}
        >
          {isMobile && detailOpen ? (
            <MobileDetailBar
              title={form ? (editingId ? "Edit driver" : "Add driver") : "Driver"}
              onBack={closeDetail}
            />
          ) : null}
          {form ? (
            <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
              <form
                className="max-w-2xl rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                onSubmit={(event) => {
                  event.preventDefault();
                  void submit();
                }}
              >
                <h2 className="text-base font-semibold text-slate-900">
                  {editingId ? "Edit driver" : "Add driver"}
                </h2>

                <div className="mt-4 grid gap-3 sm:grid-cols-2">
                  <label className={LABEL_CLASS}>
                    Full name
                    <input
                      type="text"
                      required
                      minLength={2}
                      maxLength={200}
                      value={form.fullName}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, fullName: event.target.value } : current))
                      }
                      className={INPUT_CLASS}
                    />
                  </label>

                  <label className={LABEL_CLASS}>
                    Phone
                    <input
                      type="text"
                      maxLength={40}
                      value={form.phone}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, phone: event.target.value } : current))
                      }
                      className={INPUT_CLASS}
                    />
                  </label>

                  <label className={LABEL_CLASS}>
                    License number
                    <input
                      type="text"
                      maxLength={64}
                      value={form.licenseNumber}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, licenseNumber: event.target.value } : current))
                      }
                      className={INPUT_CLASS}
                    />
                  </label>

                  <label className={LABEL_CLASS}>
                    License expiry
                    <input
                      type="date"
                      value={form.licenseExpiry}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, licenseExpiry: event.target.value } : current))
                      }
                      className={INPUT_CLASS}
                    />
                  </label>

                  <label className={LABEL_CLASS}>
                    Status
                    <select
                      value={form.status}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, status: event.target.value } : current))
                      }
                      className={INPUT_CLASS}
                    >
                      {DRIVER_STATUSES.map((status) => (
                        <option key={status} value={status}>
                          {driverStatusLabel(status)}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className={`${LABEL_CLASS} sm:col-span-2`}>
                    Notes
                    <textarea
                      maxLength={2000}
                      value={form.notes}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, notes: event.target.value } : current))
                      }
                      className={`${INPUT_CLASS} min-h-[72px]`}
                    />
                  </label>
                </div>

                {formError ? (
                  <p className="mt-3 flex items-start gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                    <TriangleAlert size={14} className="mt-0.5 shrink-0" />
                    {formError}
                  </p>
                ) : null}

                <div className="mt-4 flex flex-wrap gap-2">
                  <button
                    type="submit"
                    disabled={saving}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {saving ? "Saving..." : editingId ? "Save changes" : "Add driver"}
                  </button>
                  <button
                    type="button"
                    onClick={cancelForm}
                    disabled={saving}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            </div>
          ) : selected ? (
            <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
              <div className="max-w-2xl space-y-4">
                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${driverStatusClass(selected.status)}`}
                    >
                      {driverStatusLabel(selected.status)}
                    </span>
                  </div>
                  <h2 className="mt-2 text-base font-semibold text-slate-900">{selected.full_name}</h2>
                  <p className="mt-1 text-xs text-slate-600">{selected.phone || "No phone"}</p>

                  <div className="mt-4 flex flex-wrap gap-2">
                    {canManage ? (
                      <>
                        <button
                          type="button"
                          onClick={() => startEdit(selected)}
                          className="rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
                        >
                          Edit driver
                        </button>
                        <button
                          type="button"
                          onClick={() => void remove(selected)}
                          disabled={removing}
                          className="rounded-lg border border-rose-200 px-3 py-1.5 text-xs font-medium text-rose-700 transition hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {removing ? "Archiving..." : "Archive driver"}
                        </button>
                      </>
                    ) : (
                      <p className="text-xs text-slate-500">Your role can view drivers but cannot edit them.</p>
                    )}
                  </div>
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <h3 className="text-sm font-semibold text-slate-800">Vehicle</h3>
                  <p className="mt-2 text-xs text-slate-600">
                    {selected.vehicle_registration_number
                      ? `Assigned to ${selected.vehicle_registration_number}`
                      : "This driver has no vehicle."}
                  </p>
                  {canAssign ? (
                    <div className="mt-3 space-y-2">
                      <label className={LABEL_CLASS}>
                        Vehicle
                        <select
                          value={assignChoice}
                          onChange={(event) => setAssignChoice(event.target.value)}
                          className={INPUT_CLASS}
                        >
                          <option value="">No vehicle</option>
                          {vehicleOptions.map((vehicle) => (
                            <option key={vehicle.id} value={vehicle.id}>
                              {vehicle.registration_number}
                            </option>
                          ))}
                          {showCurrentVehicleOption && selected.vehicle_id ? (
                            <option value={selected.vehicle_id}>
                              {selected.vehicle_registration_number ?? "Current vehicle"}
                            </option>
                          ) : null}
                        </select>
                      </label>
                      {assignError ? (
                        <p className="text-xs text-rose-700">{assignError}</p>
                      ) : null}
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          onClick={() => void assignVehicle()}
                          disabled={
                            assigning ||
                            !assignChoice ||
                            assignChoice === (selected.vehicle_id ?? "")
                          }
                          className="rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {assigning ? "Saving..." : "Assign vehicle"}
                        </button>
                        {selected.vehicle_id ? (
                          <button
                            type="button"
                            onClick={() => void unassignVehicle()}
                            disabled={assigning}
                            className="rounded-lg border border-rose-200 px-3 py-1.5 text-xs font-medium text-rose-700 transition hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-50"
                          >
                            Unassign
                          </button>
                        ) : null}
                      </div>
                      {selected.vehicle_id ? (
                        <p className="text-[11px] text-slate-500">
                          Unassign the current vehicle before assigning a different one.
                        </p>
                      ) : null}
                    </div>
                  ) : (
                    <p className="mt-3 text-xs text-slate-500">
                      Your role can view driver assignments but cannot change them.
                    </p>
                  )}
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <h3 className="text-sm font-semibold text-slate-800">Driver details</h3>
                  <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
                    <DetailRow label="Status">{driverStatusLabel(selected.status)}</DetailRow>
                    <DetailRow label="Phone">{selected.phone || "—"}</DetailRow>
                    <DetailRow label="License">{selected.license_number || "—"}</DetailRow>
                    <DetailRow label="Vehicle">
                      {selected.vehicle_registration_number || "—"}
                    </DetailRow>
                    <DetailRow label="License expiry">
                      {selected.license_expiry ? selected.license_expiry.slice(0, 10) : "—"}
                    </DetailRow>
                    <DetailRow label="Notes">{selected.notes || "—"}</DetailRow>
                    <DetailRow label="Created">{formatDateTime(selected.created_at)}</DetailRow>
                    <DetailRow label="Driver ID">
                      <span className="font-mono text-[11px]">{selected.id.slice(0, 8)}</span>
                    </DetailRow>
                  </dl>
                </div>
              </div>
            </div>
          ) : (
            <div className="flex min-h-0 flex-1 items-center justify-center bg-slate-50 p-6 text-center text-sm text-slate-500">
              <p>{canManage ? "Select a driver to view them, or add a new driver." : "Select a driver to see their details."}</p>
            </div>
          )}
        </section>
      </main>
    </AppShell>
  );
}