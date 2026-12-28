import { ShieldCheck, XCircle } from "lucide-react";

import { DetailRow, IdValue } from "@/features/alerts/DetailFields";
import {
  ALERT_TYPES,
  SEVERITIES,
  THRESHOLD_CONFIG,
  alertTypeLabel,
  formatCooldown,
  ruleScopeLabel,
  thresholdSummary,
  type RuleFormValues,
} from "@/features/alerts/presentation";
import { severityClass } from "@/features/tracking/presentation";
import type { AlertRuleRead, Vehicle } from "@/types/api";
import { formatDateTime, shortId } from "@/utils/format";

interface AlertRulePanelProps {
  mode: "empty" | "view" | "form";
  rule: AlertRuleRead | null;
  isEdit: boolean;
  form: RuleFormValues | null;
  vehicles: Vehicle[];
  canManage: boolean;
  saving: boolean;
  error: string | null;
  onChange: (patch: Partial<RuleFormValues>) => void;
  onSubmit: () => void;
  onCancel: () => void;
  onEdit: () => void;
}

const INPUT_CLASS =
  "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-100";

const LABEL_CLASS = "block text-xs font-medium text-slate-700";

export function AlertRulePanel({
  mode,
  rule,
  isEdit,
  form,
  vehicles,
  canManage,
  saving,
  error,
  onChange,
  onSubmit,
  onCancel,
  onEdit,
}: AlertRulePanelProps) {
  if (mode === "form" && form) {
    const threshold = THRESHOLD_CONFIG[form.alertType];
    const vehicleOptions = [...vehicles].sort((left, right) =>
      left.registration_number.localeCompare(right.registration_number),
    );
    const missingVehicle =
      form.vehicleId !== "" && !vehicles.some((vehicle) => vehicle.id === form.vehicleId);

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
              {isEdit ? "Edit alert rule" : "New alert rule"}
            </h2>

            <div className="mt-4 space-y-3">
              <label className={LABEL_CLASS}>
                Name
                <input
                  type="text"
                  required
                  maxLength={100}
                  value={form.name}
                  onChange={(event) => onChange({ name: event.target.value })}
                  className={INPUT_CLASS}
                  placeholder="For example: Overspeed above 60"
                />
              </label>

              <label className={LABEL_CLASS}>
                Description (optional)
                <textarea
                  rows={2}
                  maxLength={500}
                  value={form.description}
                  onChange={(event) => onChange({ description: event.target.value })}
                  className={INPUT_CLASS}
                  placeholder="What this rule checks"
                />
              </label>

              <div className="grid gap-3 sm:grid-cols-2">
                <label className={LABEL_CLASS}>
                  Alert type
                  <select
                    value={form.alertType}
                    onChange={(event) => onChange({ alertType: event.target.value })}
                    className={INPUT_CLASS}
                  >
                    {ALERT_TYPES.map((alertType) => (
                      <option key={alertType} value={alertType}>
                        {alertTypeLabel(alertType)}
                      </option>
                    ))}
                  </select>
                </label>

                <label className={LABEL_CLASS}>
                  Severity
                  <select
                    value={form.severity}
                    onChange={(event) => onChange({ severity: event.target.value })}
                    className={INPUT_CLASS}
                  >
                    {SEVERITIES.map((severity) => (
                      <option key={severity} value={severity}>
                        {severity}
                      </option>
                    ))}
                  </select>
                </label>

                <label className={LABEL_CLASS}>
                  Vehicle
                  <select
                    value={form.vehicleId}
                    onChange={(event) => onChange({ vehicleId: event.target.value })}
                    className={INPUT_CLASS}
                  >
                    <option value="">All vehicles</option>
                    {vehicleOptions.map((vehicle) => (
                      <option key={vehicle.id} value={vehicle.id}>
                        {vehicle.registration_number}
                      </option>
                    ))}
                    {missingVehicle ? (
                      <option value={form.vehicleId}>
                        {rule?.vehicle_registration_number ?? `Vehicle ${shortId(form.vehicleId)}`}
                      </option>
                    ) : null}
                  </select>
                </label>

                {threshold ? (
                  <label className={LABEL_CLASS}>
                    {threshold.label}
                    <input
                      type="number"
                      required
                      step="any"
                      min="0"
                      value={form.thresholdValue}
                      onChange={(event) => onChange({ thresholdValue: event.target.value })}
                      className={INPUT_CLASS}
                    />
                  </label>
                ) : (
                  <p className="self-end text-xs text-slate-500">
                    This alert type has no threshold value.
                  </p>
                )}

                <label className={LABEL_CLASS}>
                  Cooldown (seconds)
                  <input
                    type="number"
                    required
                    step="1"
                    min="0"
                    max="604800"
                    value={form.cooldownSeconds}
                    onChange={(event) => onChange({ cooldownSeconds: event.target.value })}
                    className={INPUT_CLASS}
                  />
                  <span className="mt-1 block font-normal text-[11px] text-slate-500">
                    Time before the same rule can alert again for the same vehicle. 0 means no
                    cooldown.
                  </span>
                </label>

                <label className="flex items-center gap-2 self-end pb-2 text-xs font-medium text-slate-700">
                  <input
                    type="checkbox"
                    checked={form.isActive}
                    onChange={(event) => onChange({ isActive: event.target.checked })}
                    className="h-4 w-4 rounded border-slate-300 text-brand-500 focus:ring-brand-100"
                  />
                  Rule is active
                </label>
              </div>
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
                <ShieldCheck size={14} />
                {saving ? "Saving..." : isEdit ? "Save changes" : "Create rule"}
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

  if (mode === "view" && rule) {
    return (
      <section className="flex min-h-0 flex-1 flex-col bg-slate-50">
        <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
          <div className="max-w-2xl space-y-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${severityClass(rule.severity)}`}
                >
                  {rule.severity}
                </span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                    rule.is_active
                      ? "bg-emerald-100 text-emerald-800"
                      : "bg-slate-100 text-slate-600"
                  }`}
                >
                  {rule.is_active ? "Active" : "Inactive"}
                </span>
                <span className="text-xs font-semibold text-slate-700">
                  {alertTypeLabel(rule.alert_type)}
                </span>
              </div>
              <h2 className="mt-2 text-base font-semibold text-slate-900">{rule.name}</h2>
              {rule.description ? (
                <p className="mt-1 text-xs text-slate-600">{rule.description}</p>
              ) : null}

              <div className="mt-4">
                {canManage ? (
                  <button
                    type="button"
                    onClick={onEdit}
                    className="rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
                  >
                    Edit rule
                  </button>
                ) : (
                  <p className="text-xs text-slate-500">
                    Your role can view alert rules but cannot create, edit or delete them.
                  </p>
                )}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-800">Rule details</h3>
              <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
                <DetailRow label="Vehicle">{ruleScopeLabel(rule)}</DetailRow>
                <DetailRow label="Threshold">{thresholdSummary(rule)}</DetailRow>
                <DetailRow label="Cooldown">{formatCooldown(rule.cooldown_seconds)}</DetailRow>
                <DetailRow label="Created">{formatDateTime(rule.created_at)}</DetailRow>
                <DetailRow label="Updated">{formatDateTime(rule.updated_at)}</DetailRow>
                <DetailRow label="Rule ID">
                  <IdValue id={rule.id} />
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
          ? "Select a rule to view or edit it, or create a new rule."
          : "Select a rule to see its details."}
      </p>
    </section>
  );
}
