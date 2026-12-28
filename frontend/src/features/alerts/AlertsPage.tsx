import { useEffect, useState } from "react";
import { Bell, ChevronLeft, ChevronRight, RefreshCw, TriangleAlert } from "lucide-react";

import { AppShell } from "@/components/AppShell";
import { AlertDetailPanel } from "@/features/alerts/AlertDetailPanel";
import {
  ALERT_STATUSES,
  ALERT_TYPES,
  alertStatusClass,
  alertStatusLabel,
  alertTypeLabel,
  vehicleLabel,
} from "@/features/alerts/presentation";
import { severityClass } from "@/features/tracking/presentation";
import {
  acknowledgeAlert,
  fetchAlert,
  fetchAlertNotifications,
  fetchAlerts,
  resolveAlert,
} from "@/services/api";
import { useAuthStore } from "@/stores/auth";
import type { AlertRead, NotificationRead, Page } from "@/types/api";
import { formatDateTime } from "@/utils/format";

const PAGE_SIZE = 25;

function errorMessage(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

export function AlertsPage() {
  const permissions = useAuthStore((state) => state.permissions);
  const canManage = permissions.includes("alerts.manage");

  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [page, setPage] = useState(1);
  const [list, setList] = useState<Page<AlertRead> | null>(null);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [listNonce, setListNonce] = useState(0);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<AlertRead | null>(null);
  const [notifications, setNotifications] = useState<NotificationRead[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [detailNonce, setDetailNonce] = useState(0);

  const [action, setAction] = useState<"acknowledge" | "resolve" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setListLoading(true);
    setListError(null);
    fetchAlerts({ status: statusFilter, type: typeFilter, page, pageSize: PAGE_SIZE })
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
        setSelectedId((current) => current ?? result.items[0]?.id ?? null);
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setListError(errorMessage(caught, "Could not load alerts."));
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
  }, [statusFilter, typeFilter, page, listNonce]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      setNotifications([]);
      setDetailError(null);
      setDetailLoading(false);
      return;
    }
    let cancelled = false;
    setDetail(null);
    setNotifications([]);
    setDetailError(null);
    setActionError(null);
    setDetailLoading(true);
    Promise.all([fetchAlert(selectedId), fetchAlertNotifications(selectedId)])
      .then(([alert, items]) => {
        if (cancelled) {
          return;
        }
        setDetail(alert);
        setNotifications(items);
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setDetailError(errorMessage(caught, "Could not load alert details."));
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
  }, [selectedId, detailNonce]);

  const runAction = async (actionType: "acknowledge" | "resolve") => {
    if (!detail) {
      return;
    }
    setAction(actionType);
    setActionError(null);
    try {
      const updated =
        actionType === "acknowledge"
          ? await acknowledgeAlert(detail.id)
          : await resolveAlert(detail.id);
      setDetail(updated);
      setListNonce((value) => value + 1);
    } catch (caught) {
      setActionError(errorMessage(caught, "Could not update the alert."));
    } finally {
      setAction(null);
    }
  };

  const refreshAll = () => {
    setListNonce((value) => value + 1);
    if (selectedId) {
      setDetailNonce((value) => value + 1);
    }
  };

  const total = list?.total ?? 0;
  const start = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const end = Math.min(total, page * PAGE_SIZE);
  const items = list?.items ?? [];

  return (
    <AppShell>
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
        <section className="flex w-full shrink-0 flex-col border-b border-slate-200 bg-white lg:w-[30rem] lg:border-b-0 lg:border-r">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <Bell size={15} />
              Alerts
            </h2>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                {total}
              </span>
              <button
                type="button"
                onClick={refreshAll}
                className="rounded-md p-1 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                title="Reload alerts and detail"
                aria-label="Reload alerts"
              >
                <RefreshCw size={14} className={listLoading ? "animate-spin" : ""} />
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 border-b border-slate-100 px-4 py-3">
            <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Status
              <select
                value={statusFilter}
                onChange={(event) => {
                  setStatusFilter(event.target.value);
                  setPage(1);
                  setSelectedId(null);
                }}
                className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs font-normal normal-case tracking-normal text-slate-700 focus:border-brand-500 focus:outline-none"
              >
                <option value="">All statuses</option>
                {ALERT_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {alertStatusLabel(status)}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Type
              <select
                value={typeFilter}
                onChange={(event) => {
                  setTypeFilter(event.target.value);
                  setPage(1);
                  setSelectedId(null);
                }}
                className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs font-normal normal-case tracking-normal text-slate-700 focus:border-brand-500 focus:outline-none"
              >
                <option value="">All types</option>
                {ALERT_TYPES.map((alertType) => (
                  <option key={alertType} value={alertType}>
                    {alertTypeLabel(alertType)}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-2 lg:max-h-none">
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
              <p className="px-2 py-4 text-xs text-slate-500">Loading alerts...</p>
            ) : items.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">
                No alerts match these filters.
              </p>
            ) : (
              <ul className="space-y-1.5">
                {items.map((alert) => {
                  const selected = alert.id === selectedId;
                  return (
                    <li key={alert.id}>
                      <button
                        type="button"
                        onClick={() => setSelectedId(alert.id)}
                        className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                          selected
                            ? "border-brand-200 bg-brand-50/60 ring-1 ring-brand-100"
                            : "border-slate-100 hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-xs font-semibold text-slate-800">
                            {vehicleLabel(alert)}
                          </span>
                          <span
                            className={`shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${severityClass(alert.severity)}`}
                          >
                            {alert.severity}
                          </span>
                        </div>
                        <p className="mt-1 line-clamp-2 text-xs text-slate-600">
                          {alert.message}
                        </p>
                        <div className="mt-1.5 flex items-center justify-between gap-2">
                          <span className="text-[10px] uppercase tracking-wide text-slate-500">
                            {alertTypeLabel(alert.alert_type)}
                          </span>
                          <span
                            className={`shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${alertStatusClass(alert.status)}`}
                          >
                            {alertStatusLabel(alert.status)}
                          </span>
                        </div>
                        <p className="mt-1 text-[10px] text-slate-400">
                          {formatDateTime(alert.occurred_at)}
                        </p>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <div className="flex items-center justify-between border-t border-slate-100 px-4 py-2 text-[11px] text-slate-500">
            <span>
              {total === 0 ? "0 alerts" : `Showing ${start}–${end} of ${total}`}
            </span>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setPage((value) => Math.max(1, value - 1))}
                disabled={page <= 1 || listLoading}
                className="inline-flex items-center gap-0.5 rounded-md border border-slate-200 px-2 py-1 font-medium text-slate-600 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
              >
                <ChevronLeft size={13} />
                Previous
              </button>
              <button
                type="button"
                onClick={() => setPage((value) => value + 1)}
                disabled={end >= total || listLoading}
                className="inline-flex items-center gap-0.5 rounded-md border border-slate-200 px-2 py-1 font-medium text-slate-600 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
              >
                Next
                <ChevronRight size={13} />
              </button>
            </div>
          </div>
        </section>

        <AlertDetailPanel
          alert={detail}
          notifications={notifications}
          loading={detailLoading}
          error={detailError}
          canManage={canManage}
          action={action}
          actionError={actionError}
          onAcknowledge={() => void runAction("acknowledge")}
          onResolve={() => void runAction("resolve")}
          onRetry={() => setDetailNonce((value) => value + 1)}
        />
      </main>
    </AppShell>
  );
}
