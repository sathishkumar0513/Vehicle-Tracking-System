export const CAMERA_STATUSES = ["active", "inactive", "faulty"] as const;
export const CAMERA_POSITIONS = ["front", "rear", "left", "right", "cabin", "other"] as const;
export const STREAM_PROTOCOLS = ["rtsp", "hls", "webrtc", "http"] as const;
export const RECORDING_STATUSES = ["available", "failed"] as const;
export const RECORDING_TRIGGERS = ["manual", "schedule", "event", "motion"] as const;
export const RECORDING_FORMATS = ["mp4", "hls", "mkv"] as const;

const STATUS_LABELS: Record<string, string> = {
  active: "Active",
  inactive: "Inactive",
  faulty: "Faulty",
  available: "Available",
  failed: "Failed",
};

const STATUS_CLASSES: Record<string, string> = {
  active: "bg-emerald-100 text-emerald-800",
  inactive: "bg-slate-100 text-slate-600",
  faulty: "bg-rose-100 text-rose-800",
  available: "bg-emerald-100 text-emerald-800",
  failed: "bg-rose-100 text-rose-800",
};

export interface CameraFormValues {
  vehicleId: string;
  name: string;
  channel: string;
  position: string;
  status: string;
  streamUrl: string;
  streamProtocol: string;
  resolution: string;
  fps: string;
  recordingEnabled: boolean;
}

export interface RecordingFormValues {
  startedAt: string;
  endedAt: string;
  playbackUrl: string;
  trigger: string;
}

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status;
}

export function statusClass(status: string): string {
  return STATUS_CLASSES[status] ?? "bg-slate-100 text-slate-700";
}

export function defaultCameraForm(vehicleId = ""): CameraFormValues {
  return {
    vehicleId,
    name: "",
    channel: "1",
    position: "front",
    status: "active",
    streamUrl: "",
    streamProtocol: "rtsp",
    resolution: "",
    fps: "",
    recordingEnabled: true,
  };
}

export function defaultRecordingForm(): RecordingFormValues {
  const now = new Date();
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
  return { startedAt: local, endedAt: "", playbackUrl: "", trigger: "manual" };
}

export function formatBytes(value: number | null): string {
  if (value === null) {
    return "—";
  }
  if (value < 1024) {
    return `${value} B`;
  }
  if (value < 1024 * 1024) {
    return `${(value / 1024).toFixed(1)} KB`;
  }
  if (value < 1024 * 1024 * 1024) {
    return `${(value / (1024 * 1024)).toFixed(1)} MB`;
  }
  return `${(value / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function formatDuration(seconds: number | null): string {
  if (seconds === null) {
    return "—";
  }
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = seconds % 60;
  if (hours > 0) {
    return `${hours}h ${minutes}m ${rest}s`;
  }
  if (minutes > 0) {
    return `${minutes}m ${rest}s`;
  }
  return `${rest}s`;
}
