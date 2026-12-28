import type { ReactNode } from "react";
import { CheckCircle2, ShieldCheck, TriangleAlert, XCircle } from "lucide-react";

import {
  alertStatusClass,
  alertStatusLabel,
  alertTypeLabel,
  channelLabel,
  deliveryStatusClass,
  vehicleLabel,
} from "@/features/alerts/presentation";
import { severityClass } from "@/features/tracking/presentation";
import type { AlertRead, NotificationRead } from "@/types/api";
import { formatDateTime, shortId } from "@/utils/format";

interface AlertDetailPanelProps {
  alert: AlertRead | null;
  notifications: NotificationRead[];
  loading: boolean;
  error: string | null;
  canManage: boolean;
  action: "acknowledge" | "resolve" | null;
  actionError: string | null;
  onAcknowledge: () => void;
  onResolve: () => void;
  onRetry: () => void;
}

function formatDetailValue(value: unknown): string {
  if (value === null || value === undefined) {
    return "—";
  }
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return JSON.stringify(value);
}

function DetailRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">{label}</dt>
      <dd className="break-words text-xs text-slate-700">{children}</dd>
    </div>
  );
}

function IdValue({ id }: { id: string | null }) {
  if (!id) {
    return <>—</>;
  }
  return (
    <span title={id} className="font-mono">
      {shortId(id)}
    </span>
  );
}

export function AlertDetailPanel({
  alert,
  notifications,
  loading,
  error,
  canManage,
  action,
  actionError,
  onAcknowledge,
  onResolve,
  onRetry,
}: AlertDetailPanelProps) {
  if (loading) {
    return (
      <section className="flex min-h-0 flex-1 items-center justify-center bg-slate-50 p-6 text-sm text-slate-500">
        Loading alert details...
      </section>
    );
  }

  if (error) {
    return (
      <section className="flex min-h-0 flex-1 items-center justify-center bg-slate-50 p-6">
        <div className="max-w-sm rounded-xl border border-slate-200 bg-white p-5 text-center shadow-sm">
          <TriangleAlert className="mx-auto text-amber-500" size={22} />
          <p className="mt-2 text-sm font-medium text-slate-800">Could not load alert details</p>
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

  if (!alert) {
    return (
      <section className="flex min-h-0 flex-1 items-center justify-center bg-slate-50 p-6 text-center text-sm text-slate-500">
        <p>Select an alert to see its details and notification records.</p>
      </section>
    );
  }

  const hasDetails = Object.keys(alert.details).length > 0;
  const busy = action !== null;

  return (
    <section className="flex min-h-0 flex-1 flex-col bg-slate-50">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4 sm:p-5">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${severityClass(alert.severity)}`}
            >
              {alert.severity}
            </span>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${alertStatusClass(alert.status)}`}
            >
              {alertStatusLabel(alert.status)}
            </span>
            <span className="text-xs font-semibold text-slate-700">
              {alertTypeLabel(alert.alert_type)}
            </span>
          </div>
          <h2 className="mt-2 text-base font-semibold text-slate-900">{alert.message}</h2>
          <p className="mt-1 text-xs text-slate-500">
            {vehicleLabel(alert)} · {formatDateTime(alert.occurred_at)}
          </p>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            {canManage ? (
              <>
                <button
                  type="button"
                  onClick={onAcknowledge}
                  disabled={alert.status !== "open" || busy}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <ShieldCheck size={14} />
                  {action === "acknowledge" ? "Acknowledging..." : "Acknowledge"}
                </button>
                <button
                  type="button"
                  onClick={onResolve}
                  disabled={alert.status === "resolved" || busy}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-medium text-emerald-800 transition hover:bg-emerald-100 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <CheckCircle2 size={14} />
                  {action === "resolve" ? "Resolving..." : "Resolve"}
                </button>
              </>
            ) : (
              <p className="text-xs text-slate-500">
                Your role can view alerts but cannot acknowledge or resolve them.
              </p>
            )}
          </div>
          {actionError ? (
            <p className="mt-2 flex items-start gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              <XCircle size={14} className="mt-0.5 shrink-0" />
              {actionError}
            </p>
          ) : null}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-800">Details</h3>
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
            <DetailRow label="Vehicle">{vehicleLabel(alert)}</DetailRow>
            <DetailRow label="Occurred">{formatDateTime(alert.occurred_at)}</DetailRow>
            <DetailRow label="Rule">
              <IdValue id={alert.rule_id} />
            </DetailRow>
            <DetailRow label="Device">
              <IdValue id={alert.device_id} />
            </DetailRow>
            <DetailRow label="Trip">
              <IdValue id={alert.trip_id} />
            </DetailRow>
            <DetailRow label="Position">
              <IdValue id={alert.position_id} />
            </DetailRow>
            <DetailRow label="Created">{formatDateTime(alert.created_at)}</DetailRow>
            <DetailRow label="Updated">{formatDateTime(alert.updated_at)}</DetailRow>
            <DetailRow label="Acknowledged">
              {alert.acknowledged_at ? (
                <>
                  {formatDateTime(alert.acknowledged_at)}
                  {alert.acknowledged_by ? (
                    <span className="block text-slate-400">
                      User <IdValue id={alert.acknowledged_by} />
                    </span>
                  ) : null}
                </>
              ) : (
                "—"
              )}
            </DetailRow>
            <DetailRow label="Resolved">
              {alert.resolved_at ? (
                <>
                  {formatDateTime(alert.resolved_at)}
                  {alert.resolved_by ? (
                    <span className="block text-slate-400">
                      User <IdValue id={alert.resolved_by} />
                    </span>
                  ) : null}
                </>
              ) : (
                "—"
              )}
            </DetailRow>
            <DetailRow label="Alert ID">
              <IdValue id={alert.id} />
            </DetailRow>
          </dl>

          {hasDetails ? (
            <div className="mt-4 border-t border-slate-100 pt-3">
              <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Alert data
              </h4>
              <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-3">
                {Object.entries(alert.details).map(([key, value]) => (
                  <DetailRow key={key} label={key}>
                    <span className="break-all">{formatDetailValue(value)}</span>
                  </DetailRow>
                ))}
              </dl>
            </div>
          ) : null}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-800">Notification records</h3>
            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
              {notifications.length}
            </span>
          </div>

          {notifications.length === 0 ? (
            <p className="mt-2 text-xs text-slate-500">No notification records for this alert.</p>
          ) : (
            <ul className="mt-3 space-y-2">
              {notifications.map((notification) => (
                <li
                  key={notification.id}
                  className="rounded-lg border border-slate-100 bg-slate-50/60 px-3 py-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-800">
                      {channelLabel(notification.channel)}
                    </span>
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${deliveryStatusClass(notification.status)}`}
                    >
                      {notification.status}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-slate-500">
                    <span>Attempts: {notification.attempts}</span>
                    <span>
                      {notification.sent_at
                        ? `Sent ${formatDateTime(notification.sent_at)}`
                        : `Created ${formatDateTime(notification.created_at)}`}
                    </span>
                  </div>
                  {notification.last_error ? (
                    <p className="mt-1 text-[11px] text-rose-700">{notification.last_error}</p>
                  ) : null}

                  {notification.delivery_logs.length > 0 ? (
                    <ul className="mt-2 space-y-1 border-t border-slate-200 pt-2">
                      {notification.delivery_logs.map((log) => (
                        <li key={log.id} className="text-[11px] text-slate-600">
                          <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                            <span className="font-medium">
                              Attempt {log.attempt} · {log.provider}
                            </span>
                            <span
                              className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${deliveryStatusClass(log.status)}`}
                            >
                              {log.status}
                            </span>
                            <span className="text-slate-400">
                              {formatDateTime(log.attempted_at)}
                            </span>
                          </div>
                          {log.error ? <p className="mt-0.5 text-rose-700">{log.error}</p> : null}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}
