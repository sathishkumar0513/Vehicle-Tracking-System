import { useEffect, useState } from "react";
import { Cpu, Plus, RefreshCw, TriangleAlert } from "lucide-react";

import { AppShell } from "@/components/AppShell";
import { MobileDetailBar } from "@/components/MobileDetailBar";
import { Pagination } from "@/components/Pagination";
import { useIsMobile } from "@/hooks/useIsMobile";
import { DevicePanel } from "@/features/devices/DevicePanel";
import {
  DEVICE_STATUSES,
  defaultDeviceForm,
  deviceStatusClass,
  deviceStatusLabel,
  isValidImei,
  normalizeImei,
  protocolLabel,
  type DeviceFormValues,
} from "@/features/devices/presentation";
import {
  assignDevice,
  createDevice,
  fetchActiveVehicles,
  fetchDeviceAssignments,
  fetchDeviceHealth,
  fetchDevices,
  unassignDevice,
  updateDevice,
} from "@/services/api";
import { useAuthStore } from "@/stores/auth";
import type {
  Device,
  DeviceAssignmentRead,
  DeviceHealthResponse,
  DevicePayload,
  Page,
  Vehicle,
} from "@/types/api";

const PAGE_SIZE = 25;

const INPUT_CLASS =
  "rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs font-normal normal-case tracking-normal text-slate-700 focus:border-brand-500 focus:outline-none";

function errorMessage(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

function formFromDevice(device: Device): DeviceFormValues {
  return {
    imei: device.imei,
    protocol: device.protocol,
    status: device.status,
    manufacturer: device.manufacturer ?? "",
    model: device.model ?? "",
    firmwareVersion: device.firmware_version ?? "",
    simNumber: device.sim_number ?? "",
    simOperator: device.sim_operator ?? "",
    apn: device.apn ?? "",
  };
}

function payloadFrom(form: DeviceFormValues): DevicePayload {
  return {
    protocol: form.protocol,
    status: form.status,
    manufacturer: form.manufacturer.trim() || null,
    model: form.model.trim() || null,
    firmware_version: form.firmwareVersion.trim() || null,
    sim_number: form.simNumber.trim() || null,
    sim_operator: form.simOperator.trim() || null,
    apn: form.apn.trim() || null,
  };
}

export function DevicesPage() {
  const permissions = useAuthStore((state) => state.permissions);
  const canManage = permissions.includes("devices.manage");
  const canAssign = permissions.includes("devices.assign");

  const [searchInput, setSearchInput] = useState("");
  const [searchTerm, setSearchTerm] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);
  const [list, setList] = useState<Page<Device> | null>(null);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [listNonce, setListNonce] = useState(0);

  const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(null);
  const [editingDeviceId, setEditingDeviceId] = useState<string | null>(null);
  const [form, setForm] = useState<DeviceFormValues | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [assignableVehicles, setAssignableVehicles] = useState<Vehicle[]>([]);
  const [vehiclesNonce, setVehiclesNonce] = useState(0);
  const [assigning, setAssigning] = useState(false);
  const [assignmentError, setAssignmentError] = useState<string | null>(null);

  const [assignments, setAssignments] = useState<DeviceAssignmentRead[]>([]);
  const [assignmentsLoading, setAssignmentsLoading] = useState(false);
  const [assignmentsError, setAssignmentsError] = useState<string | null>(null);
  const [health, setHealth] = useState<DeviceHealthResponse | null>(null);
  const [healthLoading, setHealthLoading] = useState(false);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [detailNonce, setDetailNonce] = useState(0);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearchTerm(searchInput.trim());
      setPage(1);
      setSelectedDeviceId(null);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    let cancelled = false;
    setListLoading(true);
    setListError(null);
    fetchDevices({
      search: searchTerm,
      status: statusFilter,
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
        setSelectedDeviceId((current) =>
          current && result.items.some((device) => device.id === current) ? current : null,
        );
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setListError(errorMessage(caught, "Could not load GPS devices."));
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
  }, [searchTerm, statusFilter, page, listNonce]);

  useEffect(() => {
    if (!canAssign) {
      return;
    }
    let cancelled = false;
    fetchActiveVehicles()
      .then((items) => {
        if (!cancelled) {
          setAssignableVehicles(items.filter((vehicle) => vehicle.assigned_device === null));
        }
      })
      .catch(() => {
        // The assign select shows the empty option when vehicles cannot be loaded.
      });
    return () => {
      cancelled = true;
    };
  }, [canAssign, vehiclesNonce]);

  useEffect(() => {
    if (!selectedDeviceId) {
      setAssignments([]);
      setHealth(null);
      setAssignmentsLoading(false);
      setHealthLoading(false);
      setAssignmentsError(null);
      setHealthError(null);
      return;
    }
    let cancelled = false;
    setAssignmentsLoading(true);
    setHealthLoading(true);
    setAssignmentsError(null);
    setHealthError(null);
    fetchDeviceAssignments(selectedDeviceId)
      .then((items) => {
        if (!cancelled) {
          setAssignments(items);
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setAssignments([]);
          setAssignmentsError(errorMessage(caught, "Could not load assignment history."));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setAssignmentsLoading(false);
        }
      });
    fetchDeviceHealth(selectedDeviceId)
      .then((result) => {
        if (!cancelled) {
          setHealth(result);
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setHealth(null);
          setHealthError(errorMessage(caught, "Could not load device health."));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setHealthLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedDeviceId, detailNonce]);

  const items = list?.items ?? [];
  const selectedDevice = items.find((device) => device.id === selectedDeviceId) ?? null;
  const total = list?.total ?? 0;

  const selectDevice = (deviceId: string) => {
    setSelectedDeviceId(deviceId);
    if (editingDeviceId !== null) {
      setForm(null);
      setEditingDeviceId(null);
      setFormError(null);
    }
    setAssignments([]);
    setHealth(null);
    setAssignmentError(null);
  };

  const startCreate = () => {
    setSelectedDeviceId(null);
    setEditingDeviceId(null);
    setAssignmentError(null);
    setFormError(null);
    setForm(defaultDeviceForm());
  };

  const startEdit = (device: Device) => {
    setSelectedDeviceId(device.id);
    setEditingDeviceId(device.id);
    setAssignmentError(null);
    setFormError(null);
    setForm(formFromDevice(device));
  };

  const cancelForm = () => {
    setForm(null);
    setEditingDeviceId(null);
    setFormError(null);
  };

  const refresh = () => {
    setListNonce((value) => value + 1);
    setVehiclesNonce((value) => value + 1);
    setDetailNonce((value) => value + 1);
  };

  const saveDevice = async () => {
    if (!form || saving) {
      return;
    }
    setFormError(null);
    if (editingDeviceId === null) {
      const imei = normalizeImei(form.imei);
      if (!isValidImei(imei)) {
        setFormError("IMEI must be exactly 15 digits.");
        return;
      }
    }
    setSaving(true);
    try {
      const payload = payloadFrom(form);
      const saved = editingDeviceId
        ? await updateDevice(editingDeviceId, payload)
        : await createDevice({ ...payload, imei: normalizeImei(form.imei) });
      setForm(null);
      setEditingDeviceId(null);
      setSelectedDeviceId(saved.id);
      setAssignments([]);
      setHealth(null);
      setAssignmentError(null);
      refresh();
    } catch (caught) {
      setFormError(errorMessage(caught, "Could not save the GPS device."));
    } finally {
      setSaving(false);
    }
  };

  const assign = async (vehicleId: string) => {
    if (!selectedDevice || assigning) {
      return;
    }
    setAssigning(true);
    setAssignmentError(null);
    try {
      await assignDevice(selectedDevice.id, vehicleId);
      refresh();
    } catch (caught) {
      setAssignmentError(errorMessage(caught, "Could not assign the GPS device."));
    } finally {
      setAssigning(false);
    }
  };

  const unassign = async () => {
    if (!selectedDevice || assigning) {
      return;
    }
    setAssigning(true);
    setAssignmentError(null);
    try {
      await unassignDevice(selectedDevice.id);
      refresh();
    } catch (caught) {
      setAssignmentError(errorMessage(caught, "Could not unassign the GPS device."));
    } finally {
      setAssigning(false);
    }
  };

  const panelMode = form ? "form" : selectedDevice ? "view" : "empty";
  const isMobile = useIsMobile();
  const detailOpen = panelMode !== "empty";
  const closeDetail = () => {
    if (form) {
      cancelForm();
    }
    setSelectedDeviceId(null);
  };

  return (
    <AppShell>
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
        <section
          className={`${isMobile && detailOpen ? "hidden" : "flex"} w-full shrink-0 flex-col border-b border-slate-200 bg-white lg:flex lg:w-[30rem] lg:border-b-0 lg:border-r`}
        >
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <Cpu size={15} />
              Devices
            </h2>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                {total}
              </span>
              <button
                type="button"
                onClick={refresh}
                className="rounded-md p-1 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                title="Reload devices"
                aria-label="Reload devices"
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
                  New device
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
              placeholder="Search IMEI, SIM, manufacturer or model"
              aria-label="Search devices"
            />
            <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Status
              <select
                value={statusFilter}
                onChange={(event) => {
                  setStatusFilter(event.target.value);
                  setPage(1);
                  setSelectedDeviceId(null);
                }}
                className={INPUT_CLASS}
              >
                <option value="">All statuses</option>
                {DEVICE_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {deviceStatusLabel(status)}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-2">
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
              <p className="px-2 py-4 text-xs text-slate-500">Loading devices...</p>
            ) : items.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">
                {canManage
                  ? "No devices match these filters. Use New device to register one."
                  : "No devices match these filters."}
              </p>
            ) : (
              <ul className="space-y-1.5">
                {items.map((device) => {
                  const selected = device.id === selectedDeviceId;
                  return (
                    <li key={device.id}>
                      <button
                        type="button"
                        onClick={() => selectDevice(device.id)}
                        className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                          selected
                            ? "border-brand-200 bg-brand-50/60 ring-1 ring-brand-100"
                            : "border-slate-100 hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate font-mono text-xs font-semibold text-slate-800">
                            {device.imei}
                          </span>
                          <span
                            className={`shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${deviceStatusClass(device.status)}`}
                          >
                            {deviceStatusLabel(device.status)}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] text-slate-600">
                          {protocolLabel(device.protocol)}
                          {device.manufacturer || device.model
                            ? ` · ${[device.manufacturer, device.model].filter(Boolean).join(" ")}`
                            : ""}
                        </p>
                        <p className="mt-1 text-[10px] text-slate-500">
                          {device.assigned_vehicle
                            ? `Assigned to ${device.assigned_vehicle.registration_number}`
                            : "Not assigned"}
                          {device.traccar_registered ? "" : " · Traccar not linked"}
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
            itemLabel="devices"
            onPageChange={setPage}
          />
        </section>

        <div
          className={`${isMobile && !detailOpen ? "hidden" : "flex"} min-h-0 flex-1 flex-col lg:flex`}
        >
          {isMobile && detailOpen ? (
            <MobileDetailBar
              title={form ? (editingDeviceId ? "Edit device" : "Register device") : "Device"}
              onBack={closeDetail}
            />
          ) : null}
          <DevicePanel
            mode={panelMode}
            device={selectedDevice}
            isEdit={editingDeviceId !== null}
            form={form}
            canManage={canManage}
            canAssign={canAssign}
            assignableVehicles={assignableVehicles}
            saving={saving}
            error={formError}
            assigning={assigning}
            assignmentError={assignmentError}
            assignments={assignments}
            assignmentsLoading={assignmentsLoading}
            assignmentsError={assignmentsError}
            health={health}
            healthLoading={healthLoading}
            healthError={healthError}
            onChange={(patch) =>
              setForm((current) => (current ? { ...current, ...patch } : current))
            }
            onSubmit={() => void saveDevice()}
            onCancel={cancelForm}
            onEdit={() => {
              if (selectedDevice) {
                startEdit(selectedDevice);
              }
            }}
            onAssign={(vehicleId) => void assign(vehicleId)}
            onUnassign={() => void unassign()}
          />
        </div>
      </main>
    </AppShell>
  );
}
