import { useEffect, useState } from "react";
import { Building2, RefreshCw, Settings as SettingsIcon, TriangleAlert } from "lucide-react";

import { AppShell } from "@/components/AppShell";
import {
  profileFormFrom,
  settingsFormFrom,
  type CompanyProfileFormValues,
  type CompanySettingsFormValues,
} from "@/features/settings/presentation";
import {
  fetchCompany,
  fetchCompanySettings,
  updateCompany,
  updateCompanySettings,
} from "@/services/api";
import { useAuthStore } from "@/stores/auth";
import type { CompanyRead, CompanySettingsRead } from "@/types/api";
import { formatDateTime } from "@/utils/format";

const INPUT_CLASS =
  "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-100 disabled:bg-slate-100 disabled:text-slate-500";

const LABEL_CLASS = "block text-xs font-medium text-slate-700";

function errorMessage(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

export function SettingsPage() {
  const permissions = useAuthStore((state) => state.permissions);
  const activeCompanyId = useAuthStore((state) => state.activeCompanyId);
  const canManage = permissions.includes("company.manage");
  const canRead = permissions.includes("company.read");

  const [company, setCompany] = useState<CompanyRead | null>(null);
  const [settings, setSettings] = useState<CompanySettingsRead | null>(null);
  const [profileForm, setProfileForm] = useState<CompanyProfileFormValues | null>(null);
  const [settingsForm, setSettingsForm] = useState<CompanySettingsFormValues | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);

  const [profileSaving, setProfileSaving] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);
  const [profileSuccess, setProfileSuccess] = useState<string | null>(null);

  const [settingsSaving, setSettingsSaving] = useState(false);
  const [settingsError, setSettingsError] = useState<string | null>(null);
  const [settingsSuccess, setSettingsSuccess] = useState<string | null>(null);

  useEffect(() => {
    if (!activeCompanyId || !canRead) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    Promise.all([fetchCompany(activeCompanyId), fetchCompanySettings()])
      .then(([companyData, settingsData]) => {
        if (cancelled) {
          return;
        }
        setCompany(companyData);
        setSettings(settingsData);
        setProfileForm(profileFormFrom(companyData));
        setSettingsForm(settingsFormFrom(settingsData));
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setLoadError(errorMessage(caught, "Could not load company settings."));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [activeCompanyId, canRead, nonce]);

  const refresh = () => setNonce((value) => value + 1);

  const saveProfile = async () => {
    if (!profileForm || !activeCompanyId || !canManage || profileSaving) {
      return;
    }
    setProfileError(null);
    setProfileSuccess(null);
    const name = profileForm.name.trim();
    if (name.length < 2) {
      setProfileError("Company name must be at least 2 characters.");
      return;
    }
    setProfileSaving(true);
    try {
      const updated = await updateCompany(activeCompanyId, {
        name,
        email: profileForm.email.trim() || null,
        phone: profileForm.phone.trim() || null,
        address: profileForm.address.trim() || null,
        timezone: profileForm.timezone.trim() || null,
      });
      setCompany(updated);
      setProfileForm(profileFormFrom(updated));
      setProfileSuccess("Company profile saved.");
    } catch (caught) {
      setProfileError(errorMessage(caught, "Could not save the company profile."));
    } finally {
      setProfileSaving(false);
    }
  };

  const saveSettings = async () => {
    if (!settingsForm || !canManage || settingsSaving) {
      return;
    }
    setSettingsError(null);
    setSettingsSuccess(null);
    const offline = Number(settingsForm.offline_threshold_minutes);
    const stoppage = Number(settingsForm.stoppage_threshold_minutes);
    if (!Number.isFinite(offline) || offline < 1) {
      setSettingsError("Offline threshold must be at least 1 minute.");
      return;
    }
    if (!Number.isFinite(stoppage) || stoppage < 1) {
      setSettingsError("Stoppage threshold must be at least 1 minute.");
      return;
    }
    const overspeedRaw = settingsForm.overspeed_threshold_kmh.trim();
    const overspeed = overspeedRaw === "" ? null : Number(overspeedRaw);
    if (overspeed !== null && (!Number.isFinite(overspeed) || overspeed < 1)) {
      setSettingsError("Overspeed threshold must be at least 1 km/h.");
      return;
    }
    setSettingsSaving(true);
    try {
      const updated = await updateCompanySettings({
        timezone: settingsForm.timezone.trim() || null,
        distance_unit: settingsForm.distance_unit,
        speed_unit: settingsForm.speed_unit,
        currency: settingsForm.currency.trim().toUpperCase() || null,
        offline_threshold_minutes: offline,
        overspeed_threshold_kmh: overspeed,
        stoppage_threshold_minutes: stoppage,
      });
      setSettings(updated);
      setSettingsForm(settingsFormFrom(updated));
      setSettingsSuccess("Company settings saved.");
    } catch (caught) {
      setSettingsError(errorMessage(caught, "Could not save the company settings."));
    } finally {
      setSettingsSaving(false);
    }
  };

  if (!canRead) {
    return (
      <AppShell>
        <main className="flex min-h-0 flex-1 items-center justify-center bg-slate-50 p-6 text-center text-sm text-slate-500">
          <p>Your role cannot view company settings.</p>
        </main>
      </AppShell>
    );
  }

  return (
    <AppShell>
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto bg-slate-50 p-3 sm:p-6">
        <div className="mx-auto w-full max-w-3xl space-y-6">
          <div className="flex items-center justify-between">
            <h1 className="flex items-center gap-2 text-lg font-semibold text-slate-900">
              <SettingsIcon size={18} />
              Company settings
            </h1>
            <button
              type="button"
              onClick={refresh}
              className="rounded-md p-1 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
              title="Reload"
              aria-label="Reload settings"
            >
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            </button>
          </div>

          {loadError ? (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-center">
              <TriangleAlert className="mx-auto text-rose-500" size={18} />
              <p className="mt-1 text-xs text-rose-700">{loadError}</p>
              <button
                type="button"
                onClick={refresh}
                className="mt-2 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
              >
                Try again
              </button>
            </div>
          ) : loading && !company ? (
            <p className="text-xs text-slate-500">Loading settings...</p>
          ) : (
            <>
              <section className="rounded-xl border border-slate-200 bg-white p-3 shadow-sm sm:p-4">
                <div className="flex items-center gap-2">
                  <Building2 size={16} className="text-slate-500" />
                  <h2 className="text-sm font-semibold text-slate-800">Company profile</h2>
                </div>
                {company ? (
                  <p className="mt-1 text-xs text-slate-500">
                    Code: {company.code} · Status: {company.status} · Updated{" "}
                    {formatDateTime(company.updated_at)}
                  </p>
                ) : null}

                {profileForm ? (
                  <div className="mt-4 grid gap-3 sm:grid-cols-2">
                    <label className={LABEL_CLASS}>
                      Company name
                      <input
                        type="text"
                        required
                        minLength={2}
                        maxLength={200}
                        disabled={!canManage}
                        value={profileForm.name}
                        onChange={(event) =>
                          setProfileForm((current) =>
                            current ? { ...current, name: event.target.value } : current,
                          )
                        }
                        className={INPUT_CLASS}
                      />
                    </label>

                    <label className={LABEL_CLASS}>
                      Email
                      <input
                        type="email"
                        maxLength={254}
                        disabled={!canManage}
                        value={profileForm.email}
                        onChange={(event) =>
                          setProfileForm((current) =>
                            current ? { ...current, email: event.target.value } : current,
                          )
                        }
                        className={INPUT_CLASS}
                      />
                    </label>

                    <label className={LABEL_CLASS}>
                      Phone
                      <input
                        type="text"
                        maxLength={40}
                        disabled={!canManage}
                        value={profileForm.phone}
                        onChange={(event) =>
                          setProfileForm((current) =>
                            current ? { ...current, phone: event.target.value } : current,
                          )
                        }
                        className={INPUT_CLASS}
                      />
                    </label>

                    <label className={LABEL_CLASS}>
                      Timezone
                      <input
                        type="text"
                        maxLength={64}
                        disabled={!canManage}
                        value={profileForm.timezone}
                        onChange={(event) =>
                          setProfileForm((current) =>
                            current ? { ...current, timezone: event.target.value } : current,
                          )
                        }
                        className={INPUT_CLASS}
                      />
                    </label>

                    <label className={`${LABEL_CLASS} sm:col-span-2`}>
                      Address
                      <textarea
                        maxLength={1000}
                        disabled={!canManage}
                        value={profileForm.address}
                        onChange={(event) =>
                          setProfileForm((current) =>
                            current ? { ...current, address: event.target.value } : current,
                          )
                        }
                        className={`${INPUT_CLASS} min-h-[72px]`}
                      />
                    </label>
                  </div>
                ) : null}

                {profileError ? (
                  <p className="mt-3 flex items-start gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                    <TriangleAlert size={14} className="mt-0.5 shrink-0" />
                    {profileError}
                  </p>
                ) : null}
                {profileSuccess ? (
                  <p className="mt-3 text-xs text-emerald-700">{profileSuccess}</p>
                ) : null}

                {canManage ? (
                  <div className="mt-4">
                    <button
                      type="button"
                      onClick={() => void saveProfile()}
                      disabled={profileSaving}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {profileSaving ? "Saving..." : "Save profile"}
                    </button>
                  </div>
                ) : (
                  <p className="mt-3 text-xs text-slate-500">
                    Your role can view the company profile but cannot edit it.
                  </p>
                )}
              </section>

              <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <h2 className="text-sm font-semibold text-slate-800">Company settings</h2>
                {settings ? (
                  <p className="mt-1 text-xs text-slate-500">
                    Updated {formatDateTime(settings.updated_at)}
                  </p>
                ) : null}

                {settingsForm ? (
                  <div className="mt-4 grid gap-3 sm:grid-cols-2">
                    <label className={LABEL_CLASS}>
                      Timezone
                      <input
                        type="text"
                        maxLength={64}
                        disabled={!canManage}
                        value={settingsForm.timezone}
                        onChange={(event) =>
                          setSettingsForm((current) =>
                            current ? { ...current, timezone: event.target.value } : current,
                          )
                        }
                        className={INPUT_CLASS}
                      />
                    </label>

                    <label className={LABEL_CLASS}>
                      Distance unit
                      <select
                        disabled={!canManage}
                        value={settingsForm.distance_unit}
                        onChange={(event) =>
                          setSettingsForm((current) =>
                            current ? { ...current, distance_unit: event.target.value } : current,
                          )
                        }
                        className={INPUT_CLASS}
                      >
                        {["km", "mi"].map((unit) => (
                          <option key={unit} value={unit}>
                            {unit === "km" ? "Kilometres (km)" : "Miles (mi)"}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label className={LABEL_CLASS}>
                      Speed unit
                      <select
                        disabled={!canManage}
                        value={settingsForm.speed_unit}
                        onChange={(event) =>
                          setSettingsForm((current) =>
                            current ? { ...current, speed_unit: event.target.value } : current,
                          )
                        }
                        className={INPUT_CLASS}
                      >
                        {["kmh", "mph"].map((unit) => (
                          <option key={unit} value={unit}>
                            {unit === "kmh" ? "Kilometres per hour (km/h)" : "Miles per hour (mph)"}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label className={LABEL_CLASS}>
                      Currency (3 letters)
                      <input
                        type="text"
                        maxLength={3}
                        disabled={!canManage}
                        value={settingsForm.currency}
                        onChange={(event) =>
                          setSettingsForm((current) =>
                            current ? { ...current, currency: event.target.value.toUpperCase() } : current,
                          )
                        }
                        className={INPUT_CLASS}
                      />
                    </label>

                    <label className={LABEL_CLASS}>
                      Offline threshold (minutes)
                      <input
                        type="number"
                        min={1}
                        max={1440}
                        disabled={!canManage}
                        value={settingsForm.offline_threshold_minutes}
                        onChange={(event) =>
                          setSettingsForm((current) =>
                            current ? { ...current, offline_threshold_minutes: event.target.value } : current,
                          )
                        }
                        className={INPUT_CLASS}
                      />
                    </label>

                    <label className={LABEL_CLASS}>
                      Overspeed threshold (km/h, blank for none)
                      <input
                        type="number"
                        min={1}
                        max={300}
                        disabled={!canManage}
                        value={settingsForm.overspeed_threshold_kmh}
                        onChange={(event) =>
                          setSettingsForm((current) =>
                            current ? { ...current, overspeed_threshold_kmh: event.target.value } : current,
                          )
                        }
                        className={INPUT_CLASS}
                      />
                    </label>

                    <label className={LABEL_CLASS}>
                      Stoppage threshold (minutes)
                      <input
                        type="number"
                        min={1}
                        max={1440}
                        disabled={!canManage}
                        value={settingsForm.stoppage_threshold_minutes}
                        onChange={(event) =>
                          setSettingsForm((current) =>
                            current ? { ...current, stoppage_threshold_minutes: event.target.value } : current,
                          )
                        }
                        className={INPUT_CLASS}
                      />
                    </label>
                  </div>
                ) : null}

                {settingsError ? (
                  <p className="mt-3 flex items-start gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                    <TriangleAlert size={14} className="mt-0.5 shrink-0" />
                    {settingsError}
                  </p>
                ) : null}
                {settingsSuccess ? (
                  <p className="mt-3 text-xs text-emerald-700">{settingsSuccess}</p>
                ) : null}

                {canManage ? (
                  <div className="mt-4">
                    <button
                      type="button"
                      onClick={() => void saveSettings()}
                      disabled={settingsSaving}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {settingsSaving ? "Saving..." : "Save settings"}
                    </button>
                  </div>
                ) : (
                  <p className="mt-3 text-xs text-slate-500">
                    Your role can view company settings but cannot edit them.
                  </p>
                )}
              </section>
            </>
          )}
        </div>
      </main>
    </AppShell>
  );
}