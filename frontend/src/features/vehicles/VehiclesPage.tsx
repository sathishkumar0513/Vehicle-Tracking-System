import { useEffect, useState } from "react";
import { Plus, RefreshCw, TriangleAlert, Truck } from "lucide-react";

import { AppShell } from "@/components/AppShell";
import { MobileDetailBar } from "@/components/MobileDetailBar";
import { Pagination } from "@/components/Pagination";
import { useIsMobile } from "@/hooks/useIsMobile";
import { VehiclePanel } from "@/features/vehicles/VehiclePanel";
import {
  VEHICLE_STATUSES,
  defaultVehicleForm,
  vehicleStatusClass,
  vehicleStatusLabel,
  type VehicleFormValues,
} from "@/features/vehicles/presentation";
import {
  archiveVehicle,
  createVehicle,
  fetchVehicleCategories,
  fetchVehicles,
  updateVehicle,
} from "@/services/api";
import { useAuthStore } from "@/stores/auth";
import type {
  Page,
  Vehicle,
  VehicleCategoryRead,
  VehiclePayload,
} from "@/types/api";

const PAGE_SIZE = 25;

const INPUT_CLASS =
  "rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs font-normal normal-case tracking-normal text-slate-700 focus:border-brand-500 focus:outline-none";

function errorMessage(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

function formFromVehicle(vehicle: Vehicle): VehicleFormValues {
  return {
    registrationNumber: vehicle.registration_number,
    category: vehicle.category_code,
    status: vehicle.status,
    manufacturer: vehicle.manufacturer ?? "",
    model: vehicle.model ?? "",
    year: vehicle.year !== null ? String(vehicle.year) : "",
    fuelType: vehicle.fuel_type ?? "",
    odometerKm:
      vehicle.odometer_km !== null && vehicle.odometer_km !== undefined
        ? String(vehicle.odometer_km)
        : "",
    chassisNumber: vehicle.chassis_number ?? "",
    engineNumber: vehicle.engine_number ?? "",
    registrationExpiry: vehicle.registration_expiry?.slice(0, 10) ?? "",
    insuranceExpiry: vehicle.insurance_expiry?.slice(0, 10) ?? "",
    fitnessExpiry: vehicle.fitness_expiry?.slice(0, 10) ?? "",
  };
}

function payloadFrom(form: VehicleFormValues): VehiclePayload | string {
  const registration = form.registrationNumber.trim();
  if (!registration) {
    return "Enter a registration number.";
  }
  if (!form.category) {
    return "Select a vehicle category.";
  }
  let year: number | null = null;
  if (form.year.trim() !== "") {
    year = Number(form.year);
    if (!Number.isInteger(year) || year < 1900 || year > 2100) {
      return "Year must be a whole number from 1900 to 2100.";
    }
  }
  let odometer: number | null = null;
  if (form.odometerKm.trim() !== "") {
    odometer = Number(form.odometerKm);
    if (!Number.isFinite(odometer) || odometer < 0) {
      return "Odometer must be 0 or more.";
    }
  }
  return {
    registration_number: registration,
    category: form.category,
    manufacturer: form.manufacturer.trim() || null,
    model: form.model.trim() || null,
    year,
    fuel_type: form.fuelType || null,
    chassis_number: form.chassisNumber.trim() || null,
    engine_number: form.engineNumber.trim() || null,
    registration_expiry: form.registrationExpiry || null,
    insurance_expiry: form.insuranceExpiry || null,
    fitness_expiry: form.fitnessExpiry || null,
    status: form.status,
    odometer_km: odometer,
  };
}

export function VehiclesPage() {
  const permissions = useAuthStore((state) => state.permissions);
  const canManage = permissions.includes("vehicles.manage");

  const [searchInput, setSearchInput] = useState("");
  const [searchTerm, setSearchTerm] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [page, setPage] = useState(1);
  const [list, setList] = useState<Page<Vehicle> | null>(null);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [listNonce, setListNonce] = useState(0);
  const [categories, setCategories] = useState<VehicleCategoryRead[]>([]);

  const [selectedVehicleId, setSelectedVehicleId] = useState<string | null>(null);
  const [editingVehicleId, setEditingVehicleId] = useState<string | null>(null);
  const [form, setForm] = useState<VehicleFormValues | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [confirmArchiveId, setConfirmArchiveId] = useState<string | null>(null);
  const [archivingId, setArchivingId] = useState<string | null>(null);
  const [archiveError, setArchiveError] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearchTerm(searchInput.trim());
      setPage(1);
      setSelectedVehicleId(null);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    let cancelled = false;
    fetchVehicleCategories()
      .then((items) => {
        if (!cancelled) {
          setCategories(items);
        }
      })
      .catch(() => {
        // Category options fall back to the current form value.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    setListLoading(true);
    setListError(null);
    fetchVehicles({
      search: searchTerm,
      status: statusFilter,
      category: categoryFilter,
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
        setSelectedVehicleId((current) =>
          current && result.items.some((vehicle) => vehicle.id === current) ? current : null,
        );
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setListError(errorMessage(caught, "Could not load vehicles."));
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
  }, [searchTerm, statusFilter, categoryFilter, page, listNonce]);

  const items = list?.items ?? [];
  const selectedVehicle = items.find((vehicle) => vehicle.id === selectedVehicleId) ?? null;
  const total = list?.total ?? 0;

  const startCreate = () => {
    setSelectedVehicleId(null);
    setEditingVehicleId(null);
    setConfirmArchiveId(null);
    setArchiveError(null);
    setFormError(null);
    setForm(defaultVehicleForm(categories.map((category) => category.code)));
  };

  const startEdit = (vehicle: Vehicle) => {
    setSelectedVehicleId(vehicle.id);
    setEditingVehicleId(vehicle.id);
    setConfirmArchiveId(null);
    setArchiveError(null);
    setFormError(null);
    setForm(formFromVehicle(vehicle));
  };

  const cancelForm = () => {
    setForm(null);
    setEditingVehicleId(null);
    setFormError(null);
  };

  const saveVehicle = async () => {
    if (!form || saving) {
      return;
    }
    const payload = payloadFrom(form);
    if (typeof payload === "string") {
      setFormError(payload);
      return;
    }
    setSaving(true);
    setFormError(null);
    try {
      const saved = editingVehicleId
        ? await updateVehicle(editingVehicleId, payload)
        : await createVehicle(payload);
      setForm(null);
      setEditingVehicleId(null);
      setSelectedVehicleId(saved.id);
      setListNonce((value) => value + 1);
    } catch (caught) {
      setFormError(errorMessage(caught, "Could not save the vehicle."));
    } finally {
      setSaving(false);
    }
  };

  const archive = async (vehicle: Vehicle) => {
    setArchivingId(vehicle.id);
    setArchiveError(null);
    try {
      await archiveVehicle(vehicle.id);
      setConfirmArchiveId(null);
      if (editingVehicleId === vehicle.id) {
        setForm(null);
        setEditingVehicleId(null);
      }
      if (selectedVehicleId === vehicle.id) {
        setSelectedVehicleId(null);
      }
      setListNonce((value) => value + 1);
    } catch (caught) {
      setArchiveError(errorMessage(caught, "Could not archive the vehicle."));
    } finally {
      setArchivingId(null);
    }
  };

  const refresh = () => {
    setListNonce((value) => value + 1);
  };

  const panelMode = form ? "form" : selectedVehicle ? "view" : "empty";
  const isMobile = useIsMobile();
  const detailOpen = panelMode !== "empty";
  const closeDetail = () => {
    if (form) {
      cancelForm();
    }
    setSelectedVehicleId(null);
  };

  return (
    <AppShell>
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
        <section
          className={`${isMobile && detailOpen ? "hidden" : "flex"} w-full shrink-0 flex-col border-b border-slate-200 bg-white lg:flex lg:w-[30rem] lg:border-b-0 lg:border-r`}
        >
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <Truck size={15} />
              Vehicles
            </h2>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                {total}
              </span>
              <button
                type="button"
                onClick={refresh}
                className="rounded-md p-1 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                title="Reload vehicles"
                aria-label="Reload vehicles"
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
                  New vehicle
                </button>
              ) : null}
            </div>
          </div>

          <div className="space-y-2 border-b border-slate-100 px-4 py-3">
            <input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              className={`${INPUT_CLASS} w-full`}
              placeholder="Search registration, manufacturer or model"
              aria-label="Search vehicles"
            />
            <div className="grid grid-cols-2 gap-2">
              <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Category
                <select
                  value={categoryFilter}
                  onChange={(event) => {
                    setCategoryFilter(event.target.value);
                    setPage(1);
                    setSelectedVehicleId(null);
                  }}
                  className={INPUT_CLASS}
                >
                  <option value="">All categories</option>
                  {categories.map((category) => (
                    <option key={category.code} value={category.code}>
                      {category.name}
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
                    setPage(1);
                    setSelectedVehicleId(null);
                  }}
                  className={INPUT_CLASS}
                >
                  <option value="">All statuses</option>
                  {VEHICLE_STATUSES.map((status) => (
                    <option key={status} value={status}>
                      {vehicleStatusLabel(status)}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            {archiveError ? (
              <p className="m-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                {archiveError}
              </p>
            ) : null}
            {listError ? (
              <div className="m-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-center">
                <TriangleAlert className="mx-auto text-rose-500" size={18} />
                <p className="mt-1 text-xs text-rose-700">{listError}</p>
                <button
                  type="button"
                  onClick={refresh}
                  className="mt-2 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
                >
                  Try again
                </button>
              </div>
            ) : listLoading && items.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">Loading vehicles...</p>
            ) : items.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">
                {canManage
                  ? "No vehicles match these filters. Use New vehicle to add one."
                  : "No vehicles match these filters."}
              </p>
            ) : (
              <ul className="space-y-1.5">
                {items.map((vehicle) => {
                  const selected = vehicle.id === selectedVehicleId;
                  const confirming = confirmArchiveId === vehicle.id;
                  return (
                    <li
                      key={vehicle.id}
                      className={`rounded-lg border px-3 py-2 transition ${
                        selected
                          ? "border-brand-200 bg-brand-50/60 ring-1 ring-brand-100"
                          : "border-slate-100 hover:bg-slate-50"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedVehicleId(vehicle.id);
                          if (editingVehicleId !== null) {
                            setForm(null);
                            setEditingVehicleId(null);
                            setFormError(null);
                          }
                          setConfirmArchiveId(null);
                        }}
                        className="w-full text-left"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-xs font-semibold text-slate-800">
                            {vehicle.registration_number}
                          </span>
                          <span
                            className={`shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${vehicleStatusClass(vehicle.status)}`}
                          >
                            {vehicleStatusLabel(vehicle.status)}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] text-slate-600">
                          {vehicle.category_name}
                          {vehicle.manufacturer || vehicle.model
                            ? ` · ${[vehicle.manufacturer, vehicle.model].filter(Boolean).join(" ")}`
                            : ""}
                        </p>
                        <p className="mt-1 text-[10px] text-slate-500">
                          {vehicle.assigned_device
                            ? `Device ${vehicle.assigned_device.imei}`
                            : "No device assigned"}
                        </p>
                      </button>

                      {canManage ? (
                        <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-2">
                          {confirming ? (
                            <>
                              <span className="text-[11px] text-slate-600">
                                Archive this vehicle?
                              </span>
                              <button
                                type="button"
                                onClick={() => void archive(vehicle)}
                                disabled={archivingId === vehicle.id}
                                className="rounded-md bg-rose-600 px-2 py-1 text-[11px] font-medium text-white transition hover:bg-rose-700 disabled:cursor-not-allowed disabled:opacity-50"
                              >
                                {archivingId === vehicle.id ? "Archiving..." : "Confirm archive"}
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmArchiveId(null)}
                                disabled={archivingId === vehicle.id}
                                className="rounded-md border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-600 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                              >
                                Cancel
                              </button>
                            </>
                          ) : (
                            <>
                              <button
                                type="button"
                                onClick={() => startEdit(vehicle)}
                                className="rounded-md border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-700 transition hover:bg-slate-50"
                              >
                                Edit
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setConfirmArchiveId(vehicle.id);
                                  setArchiveError(null);
                                }}
                                className="rounded-md border border-rose-200 px-2 py-1 text-[11px] font-medium text-rose-700 transition hover:bg-rose-50"
                              >
                                Archive
                              </button>
                            </>
                          )}
                        </div>
                      ) : null}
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
            itemLabel="vehicles"
            onPageChange={setPage}
          />
        </section>

        <div
          className={`${isMobile && !detailOpen ? "hidden" : "flex"} min-h-0 flex-1 flex-col lg:flex`}
        >
          {isMobile && detailOpen ? (
            <MobileDetailBar
              title={form ? (editingVehicleId ? "Edit vehicle" : "New vehicle") : "Vehicle"}
              onBack={closeDetail}
            />
          ) : null}
          <VehiclePanel
            mode={panelMode}
            vehicle={selectedVehicle}
            isEdit={editingVehicleId !== null}
            form={form}
            categories={categories}
            canManage={canManage}
            saving={saving}
            error={formError}
            onChange={(patch) =>
              setForm((current) => (current ? { ...current, ...patch } : current))
            }
            onSubmit={() => void saveVehicle()}
            onCancel={cancelForm}
            onEdit={() => {
              if (selectedVehicle) {
                startEdit(selectedVehicle);
              }
            }}
          />
        </div>
      </main>
    </AppShell>
  );
}
