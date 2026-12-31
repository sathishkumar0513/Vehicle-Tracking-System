import { useEffect, useState } from "react";
import { Camera, Plus, RefreshCw, TriangleAlert, Video } from "lucide-react";

import { AppShell } from "@/components/AppShell";
import { DetailRow, IdValue } from "@/components/DetailFields";
import { MobileDetailBar } from "@/components/MobileDetailBar";
import { useIsMobile } from "@/hooks/useIsMobile";
import { Pagination } from "@/components/Pagination";
import { CctvLivePlayer } from "@/features/cctv/CctvLivePlayer";
import {
  CAMERA_POSITIONS,
  CAMERA_STATUSES,
  RECORDING_TRIGGERS,
  STREAM_PROTOCOLS,
  defaultCameraForm,
  defaultRecordingForm,
  formatBytes,
  formatDuration,
  statusClass,
  statusLabel,
  type CameraFormValues,
  type RecordingFormValues,
} from "@/features/cctv/presentation";
import {
  archiveCctvCamera,
  createCctvCamera,
  createCctvRecording,
  deleteCctvRecording,
  fetchAllVehicles,
  fetchCctvCameraLive,
  fetchCctvCameras,
  fetchCctvRecordings,
  fetchRecordingPlayback,
  updateCctvCamera,
} from "@/services/api";
import { useAuthStore } from "@/stores/auth";
import type {
  CctvCamera,
  CctvCameraLive,
  CctvCameraPayload,
  CctvRecording,
  CctvRecordingPayload,
  Page,
  Vehicle,
} from "@/types/api";
import { formatDateTime } from "@/utils/format";

const PAGE_SIZE = 25;

const INPUT_CLASS =
  "rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs font-normal normal-case tracking-normal text-slate-700 focus:border-brand-500 focus:outline-none";

const FORM_INPUT_CLASS =
  "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-100";

const LABEL_CLASS = "block text-xs font-medium text-slate-700";

function errorMessage(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

function titleCase(value: string): string {
  return value ? value.charAt(0).toUpperCase() + value.slice(1) : value;
}

function formFromCamera(camera: CctvCamera): CameraFormValues {
  return {
    vehicleId: camera.vehicle_id,
    name: camera.name,
    channel: String(camera.channel),
    position: camera.position,
    status: camera.status,
    streamUrl: camera.stream_url,
    streamProtocol: camera.stream_protocol,
    resolution: camera.resolution ?? "",
    fps: camera.fps !== null ? String(camera.fps) : "",
    recordingEnabled: camera.recording_enabled,
  };
}

function payloadFrom(form: CameraFormValues): CctvCameraPayload | string {
  if (!form.vehicleId) {
    return "Select a vehicle.";
  }
  if (!form.name.trim()) {
    return "Enter a camera name.";
  }
  if (!form.streamUrl.trim()) {
    return "Enter a stream URL.";
  }
  const channel = Number(form.channel);
  if (!Number.isInteger(channel) || channel < 1 || channel > 64) {
    return "Channel must be a whole number from 1 to 64.";
  }
  let fps: number | null = null;
  if (form.fps.trim() !== "") {
    fps = Number(form.fps);
    if (!Number.isInteger(fps) || fps < 1 || fps > 120) {
      return "FPS must be a whole number from 1 to 120.";
    }
  }
  return {
    name: form.name.trim(),
    channel,
    position: form.position,
    status: form.status,
    stream_url: form.streamUrl.trim(),
    stream_protocol: form.streamProtocol,
    resolution: form.resolution.trim() || null,
    fps,
    recording_enabled: form.recordingEnabled,
  };
}

function recordingPayloadFrom(
  cameraId: string,
  form: RecordingFormValues,
): CctvRecordingPayload | string {
  if (!form.startedAt) {
    return "Enter a start time.";
  }
  return {
    camera_id: cameraId,
    started_at: new Date(form.startedAt).toISOString(),
    ended_at: form.endedAt ? new Date(form.endedAt).toISOString() : null,
    playback_url: form.playbackUrl.trim() || null,
    trigger: form.trigger,
  };
}

export function CctvPage() {
  const permissions = useAuthStore((state) => state.permissions);
  const canManage = permissions.includes("cctv.manage");

  const [searchInput, setSearchInput] = useState("");
  const [searchTerm, setSearchTerm] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);
  const [list, setList] = useState<Page<CctvCamera> | null>(null);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [listNonce, setListNonce] = useState(0);

  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [selectedCameraId, setSelectedCameraId] = useState<string | null>(null);
  const [editingCameraId, setEditingCameraId] = useState<string | null>(null);
  const [form, setForm] = useState<CameraFormValues | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [live, setLive] = useState<CctvCameraLive | null>(null);
  const [liveLoading, setLiveLoading] = useState(false);
  const [liveError, setLiveError] = useState<string | null>(null);

  const [recordings, setRecordings] = useState<CctvRecording[] | null>(null);
  const [recordingsLoading, setRecordingsLoading] = useState(false);
  const [recordingsError, setRecordingsError] = useState<string | null>(null);
  const [recordingForm, setRecordingForm] = useState<RecordingFormValues | null>(null);
  const [recordingError, setRecordingError] = useState<string | null>(null);
  const [savingRecording, setSavingRecording] = useState(false);
  const [playbackUrl, setPlaybackUrl] = useState<string | null>(null);
  const [playbackError, setPlaybackError] = useState<string | null>(null);
  const [detailNonce, setDetailNonce] = useState(0);
  const [archiving, setArchiving] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearchTerm(searchInput.trim());
      setPage(1);
      setSelectedCameraId(null);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    let cancelled = false;
    setListLoading(true);
    setListError(null);
    fetchCctvCameras({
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
        setSelectedCameraId((current) =>
          current && result.items.some((camera) => camera.id === current) ? current : null,
        );
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setListError(errorMessage(caught, "Could not load CCTV cameras."));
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
    if (!canManage) {
      return;
    }
    let cancelled = false;
    fetchAllVehicles()
      .then((items) => {
        if (!cancelled) {
          setVehicles(items);
        }
      })
      .catch(() => {
        // Vehicle options stay empty when vehicles cannot be loaded.
      });
    return () => {
      cancelled = true;
    };
  }, [canManage]);

  useEffect(() => {
    setLive(null);
    setLiveError(null);
    setPlaybackUrl(null);
    setPlaybackError(null);
    setRecordingForm(null);
    setRecordingError(null);
    if (!selectedCameraId) {
      setRecordings(null);
      setRecordingsLoading(false);
      setRecordingsError(null);
      return;
    }
    let cancelled = false;
    setRecordingsLoading(true);
    setRecordingsError(null);
    fetchCctvRecordings({ cameraId: selectedCameraId, pageSize: 100 })
      .then((result) => {
        if (!cancelled) {
          setRecordings(result.items);
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setRecordings([]);
          setRecordingsError(errorMessage(caught, "Could not load recordings."));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setRecordingsLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedCameraId, detailNonce]);

  const items = list?.items ?? [];
  const selectedCamera = items.find((camera) => camera.id === selectedCameraId) ?? null;
  const total = list?.total ?? 0;

  const refresh = () => {
    setListNonce((value) => value + 1);
    setDetailNonce((value) => value + 1);
  };

  const selectCamera = (cameraId: string) => {
    setSelectedCameraId(cameraId);
    if (editingCameraId !== null) {
      setForm(null);
      setEditingCameraId(null);
      setFormError(null);
    }
  };

  const startCreate = () => {
    setSelectedCameraId(null);
    setEditingCameraId(null);
    setFormError(null);
    setForm(defaultCameraForm(vehicles[0]?.id ?? ""));
  };

  const startEdit = (camera: CctvCamera) => {
    setSelectedCameraId(camera.id);
    setEditingCameraId(camera.id);
    setFormError(null);
    setForm(formFromCamera(camera));
  };

  const cancelForm = () => {
    setForm(null);
    setEditingCameraId(null);
    setFormError(null);
  };

  const saveCamera = async () => {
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
      const saved = editingCameraId
        ? await updateCctvCamera(editingCameraId, payload)
        : await createCctvCamera({ ...payload, vehicle_id: form.vehicleId });
      setForm(null);
      setEditingCameraId(null);
      setSelectedCameraId(saved.id);
      refresh();
    } catch (caught) {
      setFormError(errorMessage(caught, "Could not save the camera."));
    } finally {
      setSaving(false);
    }
  };

  const archiveCamera = async (camera: CctvCamera) => {
    if (archiving) {
      return;
    }
    setArchiving(true);
    try {
      await archiveCctvCamera(camera.id);
      setSelectedCameraId(null);
      if (editingCameraId === camera.id) {
        setForm(null);
        setEditingCameraId(null);
      }
      refresh();
    } catch (caught) {
      setLiveError(errorMessage(caught, "Could not archive the camera."));
    } finally {
      setArchiving(false);
    }
  };

  const openLive = async (cameraId: string, keepCurrent = false) => {
    setLiveLoading(!keepCurrent);
    setLiveError(null);
    if (!keepCurrent) {
      setLive(null);
    }
    try {
      setLive(await fetchCctvCameraLive(cameraId));
    } catch (caught) {
      setLiveError(errorMessage(caught, "Could not start the live stream."));
    } finally {
      setLiveLoading(false);
    }
  };

  // Signed live links expire. Get a new link shortly before expiry so the
  // player keeps playing. A new live object restarts the player with the link.
  useEffect(() => {
    if (!live || !live.relayed || !live.expires_in_seconds) {
      return;
    }
    const cameraId = live.camera_id;
    const delay = Math.max(15, live.expires_in_seconds - 30) * 1000;
    const timer = window.setTimeout(() => {
      void openLive(cameraId, true);
    }, delay);
    return () => window.clearTimeout(timer);
  }, [live]);

  const saveRecording = async () => {
    if (!selectedCamera || !recordingForm || savingRecording) {
      return;
    }
    const payload = recordingPayloadFrom(selectedCamera.id, recordingForm);
    if (typeof payload === "string") {
      setRecordingError(payload);
      return;
    }
    setSavingRecording(true);
    setRecordingError(null);
    try {
      await createCctvRecording(payload);
      setRecordingForm(null);
      setDetailNonce((value) => value + 1);
    } catch (caught) {
      setRecordingError(errorMessage(caught, "Could not add the recording."));
    } finally {
      setSavingRecording(false);
    }
  };

  const playRecording = async (recordingId: string) => {
    setPlaybackError(null);
    setPlaybackUrl(null);
    try {
      const result = await fetchRecordingPlayback(recordingId);
      setPlaybackUrl(result.playback_url ?? result.storage_path);
    } catch (caught) {
      setPlaybackError(errorMessage(caught, "Could not load playback."));
    }
  };

  const removeRecording = async (recordingId: string) => {
    setRecordingError(null);
    try {
      await deleteCctvRecording(recordingId);
      setDetailNonce((value) => value + 1);
    } catch (caught) {
      setRecordingError(errorMessage(caught, "Could not delete the recording."));
    }
  };

  const isMobile = useIsMobile();
  const detailOpen = form !== null || selectedCamera !== null;
  const closeDetail = () => {
    if (form) {
      cancelForm();
    }
    setSelectedCameraId(null);
  };

  return (
    <AppShell>
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
        <section
          className={`${isMobile && detailOpen ? "hidden" : "flex"} w-full shrink-0 flex-col border-b border-slate-200 bg-white lg:flex lg:w-[30rem] lg:border-b-0 lg:border-r`}
        >
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <Video size={15} />
              Vehicle CCTV
            </h2>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                {total}
              </span>
              <button
                type="button"
                onClick={refresh}
                className="rounded-md p-2 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                title="Reload cameras"
                aria-label="Reload cameras"
              >
                <RefreshCw size={14} className={listLoading ? "animate-spin" : ""} />
              </button>
              {canManage ? (
                <button
                  type="button"
                  onClick={startCreate}
                  className="inline-flex min-h-9 items-center gap-1 rounded-lg bg-brand-500 px-3 py-2 text-xs font-medium text-white transition hover:bg-brand-600"
                >
                  <Plus size={13} />
                  New camera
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
              placeholder="Search camera, vehicle or stream URL"
              aria-label="Search cameras"
            />
            <label className="flex flex-col gap-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Status
              <select
                value={statusFilter}
                onChange={(event) => {
                  setStatusFilter(event.target.value);
                  setPage(1);
                  setSelectedCameraId(null);
                }}
                className={INPUT_CLASS}
              >
                <option value="">All statuses</option>
                {CAMERA_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {statusLabel(status)}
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
              <p className="px-2 py-4 text-xs text-slate-500">Loading cameras...</p>
            ) : items.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">
                {canManage
                  ? "No cameras match these filters. Use New camera to add one."
                  : "No cameras match these filters."}
              </p>
            ) : (
              <ul className="space-y-1.5">
                {items.map((camera) => {
                  const selected = camera.id === selectedCameraId;
                  return (
                    <li key={camera.id}>
                      <button
                        type="button"
                        onClick={() => selectCamera(camera.id)}
                        className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                          selected
                            ? "border-brand-200 bg-brand-50/60 ring-1 ring-brand-100"
                            : "border-slate-100 hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-xs font-semibold text-slate-800">
                            {camera.name}
                          </span>
                          <span
                            className={`shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${statusClass(camera.status)}`}
                          >
                            {statusLabel(camera.status)}
                          </span>
                        </div>
                        <p className="mt-1 text-[11px] text-slate-600">
                          {camera.registration_number ?? "Unknown vehicle"} · Channel{" "}
                          {camera.channel} · {titleCase(camera.position)}
                        </p>
                        <p className="mt-1 text-[10px] text-slate-500">
                          {camera.stream_protocol.toUpperCase()}
                          {camera.recording_enabled ? " · Recording on" : " · Recording off"}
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
            itemLabel="cameras"
            onPageChange={setPage}
          />
        </section>

        <section
          className={`${isMobile && !detailOpen ? "hidden" : "flex"} min-h-0 flex-1 flex-col bg-slate-50 lg:flex`}
        >
          {isMobile && detailOpen ? (
            <MobileDetailBar
              title={form ? (editingCameraId ? "Edit camera" : "Add camera") : "Camera"}
              onBack={closeDetail}
            />
          ) : null}
          {form ? (
            <div className="p-4 sm:p-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto">
              <form
                className="max-w-2xl rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                onSubmit={(event) => {
                  event.preventDefault();
                  void saveCamera();
                }}
              >
                <h2 className="text-base font-semibold text-slate-900">
                  {editingCameraId ? "Edit camera" : "Add camera"}
                </h2>
                <div className="mt-4 grid gap-3 sm:grid-cols-2">
                  <label className={LABEL_CLASS}>
                    Vehicle
                    <select
                      value={form.vehicleId}
                      onChange={(event) =>
                        setForm((current) =>
                          current ? { ...current, vehicleId: event.target.value } : current,
                        )
                      }
                      disabled={editingCameraId !== null}
                      className={`${FORM_INPUT_CLASS} ${editingCameraId !== null ? "bg-slate-50 text-slate-500" : ""}`}
                    >
                      <option value="">Select a vehicle</option>
                      {vehicles.map((vehicle) => (
                        <option key={vehicle.id} value={vehicle.id}>
                          {vehicle.registration_number}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className={LABEL_CLASS}>
                    Name
                    <input
                      type="text"
                      required
                      maxLength={100}
                      value={form.name}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, name: event.target.value } : current))
                      }
                      className={FORM_INPUT_CLASS}
                      placeholder="For example: Front camera"
                    />
                  </label>
                  <label className={LABEL_CLASS}>
                    Channel (1 to 64)
                    <input
                      type="number"
                      min={1}
                      max={64}
                      required
                      value={form.channel}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, channel: event.target.value } : current))
                      }
                      className={FORM_INPUT_CLASS}
                    />
                  </label>
                  <label className={LABEL_CLASS}>
                    Position
                    <select
                      value={form.position}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, position: event.target.value } : current))
                      }
                      className={FORM_INPUT_CLASS}
                    >
                      {CAMERA_POSITIONS.map((position) => (
                        <option key={position} value={position}>
                          {position}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className={LABEL_CLASS}>
                    Status
                    <select
                      value={form.status}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, status: event.target.value } : current))
                      }
                      className={FORM_INPUT_CLASS}
                    >
                      {CAMERA_STATUSES.map((status) => (
                        <option key={status} value={status}>
                          {statusLabel(status)}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className={LABEL_CLASS}>
                    Stream protocol
                    <select
                      value={form.streamProtocol}
                      onChange={(event) =>
                        setForm((current) =>
                          current ? { ...current, streamProtocol: event.target.value } : current,
                        )
                      }
                      className={FORM_INPUT_CLASS}
                    >
                      {STREAM_PROTOCOLS.map((protocol) => (
                        <option key={protocol} value={protocol}>
                          {protocol.toUpperCase()}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className={`${LABEL_CLASS} sm:col-span-2`}>
                    Stream URL
                    <input
                      type="text"
                      required
                      maxLength={500}
                      value={form.streamUrl}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, streamUrl: event.target.value } : current))
                      }
                      className={FORM_INPUT_CLASS}
                      placeholder="rtsp://cctv.local/vehicle/1/front"
                    />
                    <span className="mt-1 block text-[11px] font-normal text-slate-500">
                      The password is hidden in the form. Leave the value unchanged to keep
                      the saved URL.
                    </span>
                  </label>
                  <label className={LABEL_CLASS}>
                    Resolution
                    <input
                      type="text"
                      maxLength={20}
                      value={form.resolution}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, resolution: event.target.value } : current))
                      }
                      className={FORM_INPUT_CLASS}
                      placeholder="For example: 1080p"
                    />
                  </label>
                  <label className={LABEL_CLASS}>
                    FPS (1 to 120)
                    <input
                      type="number"
                      min={1}
                      max={120}
                      value={form.fps}
                      onChange={(event) =>
                        setForm((current) => (current ? { ...current, fps: event.target.value } : current))
                      }
                      className={FORM_INPUT_CLASS}
                      placeholder="For example: 25"
                    />
                  </label>
                  <label className="flex items-center gap-2 text-xs font-medium text-slate-700 sm:col-span-2">
                    <input
                      type="checkbox"
                      checked={form.recordingEnabled}
                      onChange={(event) =>
                        setForm((current) =>
                          current ? { ...current, recordingEnabled: event.target.checked } : current,
                        )
                      }
                    />
                    Recording enabled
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
                    <Camera size={14} />
                    {saving ? "Saving..." : editingCameraId ? "Save changes" : "Add camera"}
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
          ) : selectedCamera ? (
            <div className="p-4 sm:p-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto">
              <div className="max-w-2xl space-y-4">
                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${statusClass(selectedCamera.status)}`}
                    >
                      {statusLabel(selectedCamera.status)}
                    </span>
                    <span className="text-xs text-slate-600">
                      {selectedCamera.registration_number ?? "Unknown vehicle"} · Channel{" "}
                      {selectedCamera.channel} · {titleCase(selectedCamera.position)}
                    </span>
                  </div>
                  <h2 className="mt-2 text-base font-semibold text-slate-900">
                    {selectedCamera.name}
                  </h2>

                  <div className="mt-3 flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => void openLive(selectedCamera.id)}
                      disabled={liveLoading}
                      className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-brand-500 px-3 py-2 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      <Video size={14} />
                      {liveLoading ? "Opening..." : "Watch live"}
                    </button>
                    {canManage ? (
                      <>
                        <button
                          type="button"
                          onClick={() => startEdit(selectedCamera)}
                          className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
                        >
                          Edit camera
                        </button>
                        <button
                          type="button"
                          onClick={() => void archiveCamera(selectedCamera)}
                          disabled={archiving}
                          className="rounded-lg border border-rose-200 px-3 py-2 text-xs font-medium text-rose-700 transition hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {archiving ? "Archiving..." : "Archive camera"}
                        </button>
                      </>
                    ) : null}
                  </div>

                  {liveError ? (
                    <p className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                      {liveError}
                    </p>
                  ) : null}
                  {live ? (
                    <div className="mt-3 overflow-hidden rounded-xl border border-slate-800 bg-slate-950">
                      <CctvLivePlayer stream={live} />
                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 px-3 py-2 text-[11px] text-slate-300">
                        <span>
                          {live.name} · {live.registration_number ?? "Unknown vehicle"} ·{" "}
                          {live.stream_protocol.toUpperCase()}
                          {live.relayed ? " via relay" : ""}
                        </span>
                        <button
                          type="button"
                          onClick={() => setLive(null)}
                          className="rounded-md border border-slate-700 px-2 py-1 text-[11px] font-medium text-slate-200 transition hover:bg-slate-800"
                        >
                          Stop live
                        </button>
                      </div>
                    </div>
                  ) : null}
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <h3 className="text-sm font-semibold text-slate-800">Camera details</h3>
                  <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
                    <DetailRow label="Vehicle">
                      {selectedCamera.registration_number ?? "—"}
                    </DetailRow>
                    <DetailRow label="Channel">{selectedCamera.channel}</DetailRow>
                    <DetailRow label="Position">{titleCase(selectedCamera.position)}</DetailRow>
                    <DetailRow label="Status">{statusLabel(selectedCamera.status)}</DetailRow>
                    <DetailRow label="Protocol">
                      {selectedCamera.stream_protocol.toUpperCase()}
                    </DetailRow>
                    <DetailRow label="Resolution">{selectedCamera.resolution ?? "—"}</DetailRow>
                    <DetailRow label="FPS">{selectedCamera.fps ?? "—"}</DetailRow>
                    <DetailRow label="Recording">
                      {selectedCamera.recording_enabled ? "Enabled" : "Disabled"}
                    </DetailRow>
                    <DetailRow label="Last seen">
                      {selectedCamera.last_seen_at
                        ? formatDateTime(selectedCamera.last_seen_at)
                        : "Never"}
                    </DetailRow>
                    <div className="sm:col-span-2">
                      <DetailRow label="Stream URL">
                        <span className="break-all font-mono text-[11px]">
                          {selectedCamera.stream_url}
                        </span>
                      </DetailRow>
                    </div>
                    <DetailRow label="Created">
                      {formatDateTime(selectedCamera.created_at)}
                    </DetailRow>
                    <DetailRow label="Camera ID">
                      <IdValue id={selectedCamera.id} />
                    </DetailRow>
                  </dl>
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-slate-800">Recordings</h3>
                    {canManage ? (
                      <button
                        type="button"
                        onClick={() => {
                          setRecordingError(null);
                          setRecordingForm(recordingForm ? null : defaultRecordingForm());
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
                      >
                        <Plus size={13} />
                        {recordingForm ? "Close" : "Add recording"}
                      </button>
                    ) : null}
                  </div>

                  {recordingForm ? (
                    <div className="mt-3 rounded-lg border border-slate-100 bg-slate-50 p-3">
                      <div className="grid gap-3 sm:grid-cols-2">
                        <label className={LABEL_CLASS}>
                          Started
                          <input
                            type="datetime-local"
                            value={recordingForm.startedAt}
                            onChange={(event) =>
                              setRecordingForm({ ...recordingForm, startedAt: event.target.value })
                            }
                            className={FORM_INPUT_CLASS}
                          />
                        </label>
                        <label className={LABEL_CLASS}>
                          Ended (optional)
                          <input
                            type="datetime-local"
                            value={recordingForm.endedAt}
                            onChange={(event) =>
                              setRecordingForm({ ...recordingForm, endedAt: event.target.value })
                            }
                            className={FORM_INPUT_CLASS}
                          />
                        </label>
                        <label className={LABEL_CLASS}>
                          Trigger
                          <select
                            value={recordingForm.trigger}
                            onChange={(event) =>
                              setRecordingForm({ ...recordingForm, trigger: event.target.value })
                            }
                            className={FORM_INPUT_CLASS}
                          >
                            {RECORDING_TRIGGERS.map((trigger) => (
                              <option key={trigger} value={trigger}>
                                {trigger}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className={LABEL_CLASS}>
                          Playback URL (optional)
                          <input
                            type="text"
                            maxLength={500}
                            value={recordingForm.playbackUrl}
                            onChange={(event) =>
                              setRecordingForm({ ...recordingForm, playbackUrl: event.target.value })
                            }
                            className={FORM_INPUT_CLASS}
                            placeholder="https://cctv.local/play/clip.mp4"
                          />
                        </label>
                      </div>
                      {recordingError ? (
                        <p className="mt-2 text-xs text-rose-700">{recordingError}</p>
                      ) : null}
                      <button
                        type="button"
                        onClick={() => void saveRecording()}
                        disabled={savingRecording}
                        className="mt-3 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {savingRecording ? "Saving..." : "Save recording"}
                      </button>
                    </div>
                  ) : null}

                  {recordingsError ? (
                    <p className="mt-2 text-xs text-rose-700">{recordingsError}</p>
                  ) : recordingsLoading ? (
                    <p className="mt-2 text-xs text-slate-500">Loading recordings...</p>
                  ) : !recordings || recordings.length === 0 ? (
                    <p className="mt-2 text-xs text-slate-500">
                      No recordings for this camera yet.
                    </p>
                  ) : (
                    <ul className="mt-3 space-y-2">
                      {recordings.map((recording) => (
                        <li
                          key={recording.id}
                          className="rounded-lg border border-slate-100 bg-slate-50/60 px-3 py-2"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="text-xs font-semibold text-slate-800">
                              {formatDateTime(recording.started_at)}
                            </span>
                            <span
                              className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${statusClass(recording.status)}`}
                            >
                              {statusLabel(recording.status)}
                            </span>
                          </div>
                          <p className="mt-1 text-[11px] text-slate-600">
                            {recording.format.toUpperCase()} · {titleCase(recording.trigger)} · Duration{" "}
                            {formatDuration(recording.duration_seconds)} · Size{" "}
                            {formatBytes(recording.file_size_bytes)}
                          </p>
                          <div className="mt-2 flex flex-wrap items-center gap-2">
                            <button
                              type="button"
                              onClick={() => void playRecording(recording.id)}
                              className="rounded-md border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-700 transition hover:bg-white"
                            >
                              Get playback
                            </button>
                            {canManage ? (
                              <button
                                type="button"
                                onClick={() => void removeRecording(recording.id)}
                                className="rounded-md border border-rose-200 px-2 py-1 text-[11px] font-medium text-rose-700 transition hover:bg-rose-50"
                              >
                                Delete
                              </button>
                            ) : null}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}

                  {playbackError ? (
                    <p className="mt-2 text-xs text-rose-700">{playbackError}</p>
                  ) : null}
                  {playbackUrl ? (
                    <p className="mt-2 break-all rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11px] text-emerald-800">
                      Playback link:{" "}
                      <a
                        href={playbackUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono underline"
                      >
                        {playbackUrl}
                      </a>
                    </p>
                  ) : null}
                </div>
              </div>
            </div>
          ) : (
            <div className="flex items-center justify-center p-6 text-center text-sm text-slate-500 lg:min-h-0 lg:flex-1">
              <p>
                {canManage
                  ? "Select a camera to view it, or add a new camera."
                  : "Select a camera to see its details."}
              </p>
            </div>
          )}
        </section>
      </main>
    </AppShell>
  );
}
