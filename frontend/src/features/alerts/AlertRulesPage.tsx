import { useEffect, useState } from "react";
import { Plus, RefreshCw, ShieldCheck, TriangleAlert } from "lucide-react";

import { AppShell } from "@/components/AppShell";
import { MobileDetailBar } from "@/components/MobileDetailBar";
import { Pagination } from "@/components/Pagination";
import { useIsMobile } from "@/hooks/useIsMobile";
import { AlertRulePanel } from "@/features/alerts/AlertRulePanel";
import {
  alertTypeLabel,
  defaultRuleForm,
  formatCooldown,
  isGeofenceAlertType,
  ruleScopeLabel,
  thresholdKey,
  thresholdSummary,
  thresholdValue,
  type RuleFormValues,
} from "@/features/alerts/presentation";
import { severityClass } from "@/features/tracking/presentation";
import {
  createAlertRule,
  deleteAlertRule,
  fetchActiveVehicles,
  fetchAlertRules,
  fetchAllGeofences,
  updateAlertRule,
} from "@/services/api";
import { useAuthStore } from "@/stores/auth";
import type {
  AlertRulePayload,
  AlertRuleRead,
  GeofenceRead,
  Page,
  Vehicle,
} from "@/types/api";

const PAGE_SIZE = 25;

function errorMessage(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

function payloadFrom(form: RuleFormValues): AlertRulePayload | string {
  const name = form.name.trim();
  if (!name) {
    return "Enter a rule name.";
  }
  const key = thresholdKey(form.alertType);
  const threshold: Record<string, number> = {};
  if (key) {
    const numeric = Number(form.thresholdValue);
    if (form.thresholdValue.trim() === "" || !Number.isFinite(numeric)) {
      return "Enter a number for the threshold.";
    }
    threshold[key] = numeric;
  }
  const cooldown = Number(form.cooldownSeconds);
  if (
    form.cooldownSeconds.trim() === "" ||
    !Number.isInteger(cooldown) ||
    cooldown < 0 ||
    cooldown > 604800
  ) {
    return "Cooldown must be a whole number of seconds from 0 to 604800.";
  }
  return {
    name,
    description: form.description.trim() || null,
    alert_type: form.alertType,
    severity: form.severity,
    vehicle_id: form.vehicleId || null,
    geofence_ids: isGeofenceAlertType(form.alertType) ? form.geofenceIds : [],
    threshold,
    cooldown_seconds: cooldown,
    is_active: form.isActive,
  };
}

export function AlertRulesPage() {
  const permissions = useAuthStore((state) => state.permissions);
  const canManage = permissions.includes("alerts.manage");
  const canReadVehicles = permissions.includes("vehicles.read");
  const canReadGeofences = permissions.includes("geofences.read");

  const [page, setPage] = useState(1);
  const [list, setList] = useState<Page<AlertRuleRead> | null>(null);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [listNonce, setListNonce] = useState(0);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [geofences, setGeofences] = useState<GeofenceRead[]>([]);

  const [selectedRuleId, setSelectedRuleId] = useState<string | null>(null);
  const [editingRuleId, setEditingRuleId] = useState<string | null>(null);
  const [form, setForm] = useState<RuleFormValues | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setListLoading(true);
    setListError(null);
    fetchAlertRules({ page, pageSize: PAGE_SIZE })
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
        setSelectedRuleId((current) =>
          current && result.items.some((rule) => rule.id === current) ? current : null,
        );
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setListError(errorMessage(caught, "Could not load alert rules."));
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
  }, [page, listNonce]);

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
        // Vehicle options are optional; the rule form still allows all vehicles.
      });
    return () => {
      cancelled = true;
    };
  }, [canReadVehicles]);

  useEffect(() => {
    if (!canReadGeofences) {
      return;
    }
    let cancelled = false;
    fetchAllGeofences()
      .then((items) => {
        if (!cancelled) {
          setGeofences(items);
        }
      })
      .catch(() => {
        // Geofence options are optional; the rule form still allows all geofences.
      });
    return () => {
      cancelled = true;
    };
  }, [canReadGeofences]);

  const items = list?.items ?? [];
  const selectedRule = items.find((rule) => rule.id === selectedRuleId) ?? null;

  const startCreate = () => {
    setSelectedRuleId(null);
    setEditingRuleId(null);
    setConfirmDeleteId(null);
    setForm(defaultRuleForm("overspeed"));
    setFormError(null);
    setDeleteError(null);
  };

  const startEdit = (rule: AlertRuleRead) => {
    setSelectedRuleId(rule.id);
    setConfirmDeleteId(null);
    setEditingRuleId(rule.id);
    setForm({
      name: rule.name,
      description: rule.description ?? "",
      alertType: rule.alert_type,
      severity: rule.severity,
      vehicleId: rule.vehicle_id ?? "",
      geofenceIds: rule.geofence_ids,
      thresholdValue: thresholdValue(rule),
      cooldownSeconds: String(rule.cooldown_seconds),
      isActive: rule.is_active,
    });
    setFormError(null);
    setDeleteError(null);
  };

  const cancelForm = () => {
    setForm(null);
    setEditingRuleId(null);
    setFormError(null);
  };

  const changeForm = (patch: Partial<RuleFormValues>) => {
    setForm((current) => {
      if (!current) {
        return current;
      }
      const next = { ...current, ...patch };
      if (patch.alertType && patch.alertType !== current.alertType) {
        next.thresholdValue = defaultRuleForm(patch.alertType).thresholdValue;
        if (!isGeofenceAlertType(patch.alertType)) {
          next.geofenceIds = [];
        }
      }
      return next;
    });
  };

  const saveRule = async () => {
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
      const saved = editingRuleId
        ? await updateAlertRule(editingRuleId, payload)
        : await createAlertRule(payload);
      setForm(null);
      setEditingRuleId(null);
      setSelectedRuleId(saved.id);
      setListNonce((value) => value + 1);
    } catch (caught) {
      setFormError(errorMessage(caught, "Could not save the alert rule."));
    } finally {
      setSaving(false);
    }
  };

  const removeRule = async (rule: AlertRuleRead) => {
    setDeletingId(rule.id);
    setDeleteError(null);
    try {
      await deleteAlertRule(rule.id);
      setConfirmDeleteId(null);
      if (editingRuleId === rule.id) {
        setForm(null);
        setEditingRuleId(null);
      }
      if (selectedRuleId === rule.id) {
        setSelectedRuleId(null);
      }
      setListNonce((value) => value + 1);
    } catch (caught) {
      setDeleteError(errorMessage(caught, "Could not delete the alert rule."));
    } finally {
      setDeletingId(null);
    }
  };

  const refresh = () => {
    setListNonce((value) => value + 1);
  };

  const total = list?.total ?? 0;
  const panelMode = form ? "form" : selectedRule ? "view" : "empty";
  const isMobile = useIsMobile();
  const detailOpen = panelMode !== "empty";
  const closeDetail = () => {
    if (form) {
      cancelForm();
    }
    setSelectedRuleId(null);
  };

  return (
    <AppShell>
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
        <section
          className={`${isMobile && detailOpen ? "hidden" : "flex"} w-full shrink-0 flex-col border-b border-slate-200 bg-white lg:flex lg:w-[30rem] lg:border-b-0 lg:border-r`}
        >
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <ShieldCheck size={15} />
              Alert rules
            </h2>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                {total}
              </span>
              <button
                type="button"
                onClick={refresh}
                className="rounded-md p-1 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                title="Reload alert rules"
                aria-label="Reload alert rules"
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
                  New rule
                </button>
              ) : null}
            </div>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            {deleteError ? (
              <p className="m-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                {deleteError}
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
              <p className="px-2 py-4 text-xs text-slate-500">Loading alert rules...</p>
            ) : items.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">
                {canManage
                  ? "No alert rules yet. Use New rule to add the first one."
                  : "No alert rules in this company yet."}
              </p>
            ) : (
              <ul className="space-y-1.5">
                {items.map((rule) => {
                  const selected = rule.id === selectedRuleId;
                  const confirming = confirmDeleteId === rule.id;
                  return (
                    <li
                      key={rule.id}
                      className={`rounded-lg border px-3 py-2 transition ${
                        selected
                          ? "border-brand-200 bg-brand-50/60 ring-1 ring-brand-100"
                          : "border-slate-100 hover:bg-slate-50"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedRuleId(rule.id);
                          if (editingRuleId !== null) {
                            setForm(null);
                            setEditingRuleId(null);
                            setFormError(null);
                          }
                          setConfirmDeleteId(null);
                        }}
                        className="w-full text-left"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-xs font-semibold text-slate-800">
                            {rule.name}
                          </span>
                          <span
                            className={`shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${severityClass(rule.severity)}`}
                          >
                            {rule.severity}
                          </span>
                        </div>
                        <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[10px] uppercase tracking-wide text-slate-500">
                          <span>{alertTypeLabel(rule.alert_type)}</span>
                          <span className="rounded-full px-1.5 py-0.5 font-semibold normal-case">
                            {ruleScopeLabel(rule)}
                          </span>
                          <span
                            className={`rounded-full px-1.5 py-0.5 font-semibold uppercase ${
                              rule.is_active
                                ? "bg-emerald-100 text-emerald-800"
                                : "bg-slate-100 text-slate-600"
                            }`}
                          >
                            {rule.is_active ? "Active" : "Inactive"}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] text-slate-500">
                          {thresholdSummary(rule)} · {formatCooldown(rule.cooldown_seconds)}
                        </p>
                      </button>

                      {canManage ? (
                        <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-2">
                          {confirming ? (
                            <>
                              <span className="text-[11px] text-slate-600">Delete this rule?</span>
                              <button
                                type="button"
                                onClick={() => void removeRule(rule)}
                                disabled={deletingId === rule.id}
                                className="rounded-md bg-rose-600 px-2 py-1 text-[11px] font-medium text-white transition hover:bg-rose-700 disabled:cursor-not-allowed disabled:opacity-50"
                              >
                                {deletingId === rule.id ? "Deleting..." : "Confirm delete"}
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteId(null)}
                                disabled={deletingId === rule.id}
                                className="rounded-md border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-600 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                              >
                                Cancel
                              </button>
                            </>
                          ) : (
                            <>
                              <button
                                type="button"
                                onClick={() => startEdit(rule)}
                                className="rounded-md border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-700 transition hover:bg-slate-50"
                              >
                                Edit
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmDeleteId(rule.id)}
                                className="rounded-md border border-rose-200 px-2 py-1 text-[11px] font-medium text-rose-700 transition hover:bg-rose-50"
                              >
                                Delete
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
            itemLabel="rules"
            onPageChange={setPage}
          />
        </section>

        <div
          className={`${isMobile && !detailOpen ? "hidden" : "flex"} min-h-0 flex-1 flex-col lg:flex`}
        >
          {isMobile && detailOpen ? (
            <MobileDetailBar
              title={form ? (editingRuleId ? "Edit alert rule" : "New alert rule") : "Alert rule"}
              onBack={closeDetail}
            />
          ) : null}
          <AlertRulePanel
            mode={panelMode}
            rule={selectedRule}
            isEdit={editingRuleId !== null}
            form={form}
            vehicles={vehicles}
            geofences={geofences}
            canManage={canManage}
            saving={saving}
            error={formError}
            onChange={changeForm}
            onSubmit={() => void saveRule()}
            onCancel={cancelForm}
            onEdit={() => {
              if (selectedRule) {
                startEdit(selectedRule);
              }
            }}
          />
        </div>
      </main>
    </AppShell>
  );
}
