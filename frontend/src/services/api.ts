import type {
  AlertRead,
  AlertRulePayload,
  AlertRuleRead,
  AuthResponse,
  CompanyRead,
  CompanySettingsRead,
  CompanySettingsUpdatePayload,
  CompanyUpdatePayload,
  CompanyUserRead,
  CctvCamera,
  CctvCameraCreatePayload,
  CctvCameraLive,
  CctvCameraPayload,
  CctvRecording,
  CctvRecordingPayload,
  CctvRecordingPlayback,
  CurrentPositionRead,
  Device,
  DeviceAssignmentRead,
  Driver,
  DriverCreatePayload,
  DriverUpdatePayload,
  DeviceCreatePayload,
  DeviceHealthResponse,
  DevicePayload,
  NotificationRead,
  DailyMovementRow,
  DeviceHealthRow,
  DistanceRow,
  FleetUtilizationRow,
  GeofenceRead,
  IdleRow,
  OfflineVehicleRow,
  OverspeedRow,
  ReportExportRead,
  Page,
  RoleRead,
  TripAssignPayload,
  TripCreatePayload,
  TripDetailRead,
  TripRead,
  TripReportRow,
  UserInvitePayload,
  UserUpdatePayload,
  Vehicle,
  VehicleCategoryRead,
  VehiclePayload,
} from "@/types/api";
import {
  clearSession,
  getAccessToken,
  getRefreshToken,
  notifyUnauthorized,
  saveSession,
} from "@/services/session";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "/api/v1").replace(/\/+$/, "");
const VEHICLE_PAGE_SIZE = 100;
const MAX_TRACKED_VEHICLES = 500;

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  token?: string | null;
  skipRefresh?: boolean;
}

async function rawRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (options.token) {
    headers.Authorization = `Bearer ${options.token}`;
  }
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: options.method ?? "GET",
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    });
  } catch {
    throw new ApiError(0, "network_error", "Cannot reach the server. Check that the API is running.");
  }
  if (response.status === 204) {
    return undefined as T;
  }
  const isJson = response.headers.get("content-type")?.includes("application/json") ?? false;
  const payload: unknown = isJson ? await response.json().catch(() => null) : null;
  if (!response.ok) {
    const error = (payload as { error?: { code?: unknown; message?: unknown; details?: unknown } } | null)
      ?.error;
    throw new ApiError(
      response.status,
      typeof error?.code === "string" ? error.code : "request_failed",
      typeof error?.message === "string"
        ? error.message
        : `Request failed with status ${response.status}.`,
      error?.details,
    );
  }
  return payload as T;
}

let refreshPromise: Promise<AuthResponse> | null = null;

export async function refreshSession(): Promise<AuthResponse> {
  const token = getRefreshToken();
  if (!token) {
    throw new ApiError(401, "unauthenticated", "Please sign in.");
  }
  if (!refreshPromise) {
    refreshPromise = rawRequest<AuthResponse>("/auth/refresh", {
      method: "POST",
      body: { refresh_token: token },
    })
      .then((auth) => {
        saveSession(auth);
        return auth;
      })
      .catch((error: unknown) => {
        clearSession();
        throw error;
      })
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

function expireSession(): void {
  clearSession();
  notifyUnauthorized();
}

async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const firstToken = getAccessToken();
  try {
    return await rawRequest<T>(path, { ...options, token: firstToken });
  } catch (error) {
    const canRefresh =
      error instanceof ApiError &&
      error.status === 401 &&
      !options.skipRefresh &&
      getRefreshToken() !== null;
    if (!canRefresh) {
      throw error;
    }
    try {
      await refreshSession();
    } catch {
      expireSession();
      throw error;
    }
    try {
      return await rawRequest<T>(path, { ...options, token: getAccessToken() });
    } catch (retryError) {
      if (retryError instanceof ApiError && retryError.status === 401) {
        expireSession();
      }
      throw retryError;
    }
  }
}

export function loginRequest(email: string, password: string): Promise<AuthResponse> {
  return rawRequest<AuthResponse>("/auth/login", {
    method: "POST",
    body: { email, password },
  }).then((auth) => {
    saveSession(auth);
    return auth;
  });
}

export async function logoutRequest(): Promise<void> {
  const token = getRefreshToken();
  if (token) {
    try {
      await rawRequest<void>("/auth/logout", {
        method: "POST",
        body: { refresh_token: token },
      });
    } catch {
      // The local session is cleared even when the server cannot be reached.
    }
  }
  clearSession();
}

export async function restoreSession(): Promise<AuthResponse | null> {
  if (!getRefreshToken()) {
    return null;
  }
  try {
    return await refreshSession();
  } catch {
    // refreshSession already clears the stored session on failure.
    return null;
  }
}

export function fetchCurrentPositions(): Promise<CurrentPositionRead[]> {
  return apiRequest<CurrentPositionRead[]>("/tracking/current");
}

export interface VehicleListParams {
  search?: string;
  status?: string;
  category?: string;
  page?: number;
  pageSize?: number;
}

export function fetchVehicles({
  search,
  status,
  category,
  page = 1,
  pageSize = 25,
}: VehicleListParams = {}): Promise<Page<Vehicle>> {
  const params = new URLSearchParams();
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  if (search) {
    params.set("search", search);
  }
  if (status) {
    params.set("status", status);
  }
  if (category) {
    params.set("category", category);
  }
  return apiRequest<Page<Vehicle>>(`/vehicles?${params.toString()}`);
}

export async function fetchActiveVehicles(): Promise<Vehicle[]> {
  const items: Vehicle[] = [];
  for (let page = 1; page <= MAX_TRACKED_VEHICLES / VEHICLE_PAGE_SIZE; page += 1) {
    const result = await fetchVehicles({ status: "active", page, pageSize: VEHICLE_PAGE_SIZE });
    items.push(...result.items);
    if (items.length >= result.total || result.items.length < VEHICLE_PAGE_SIZE) {
      break;
    }
  }
  return items.slice(0, MAX_TRACKED_VEHICLES);
}

export async function fetchAllVehicles(): Promise<Vehicle[]> {
  const items: Vehicle[] = [];
  for (let page = 1; page <= 50; page += 1) {
    const result = await fetchVehicles({ page, pageSize: 100 });
    items.push(...result.items);
    if (items.length >= result.total || result.items.length < 100) {
      break;
    }
  }
  return items;
}

export function fetchVehicleCategories(): Promise<VehicleCategoryRead[]> {
  return apiRequest<VehicleCategoryRead[]>("/vehicle-categories");
}

export function createVehicle(payload: VehiclePayload): Promise<Vehicle> {
  return apiRequest<Vehicle>("/vehicles", { method: "POST", body: payload });
}

export function updateVehicle(vehicleId: string, payload: VehiclePayload): Promise<Vehicle> {
  return apiRequest<Vehicle>(`/vehicles/${vehicleId}`, { method: "PATCH", body: payload });
}

export function archiveVehicle(vehicleId: string): Promise<void> {
  return apiRequest<void>(`/vehicles/${vehicleId}`, { method: "DELETE" });
}

export interface DriverListParams {
  search?: string;
  status?: string;
  page?: number;
  pageSize?: number;
}

export function fetchDrivers({
  search,
  status,
  page = 1,
  pageSize = 25,
}: DriverListParams = {}): Promise<Page<Driver>> {
  const params = new URLSearchParams();
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  if (search) {
    params.set("search", search);
  }
  if (status) {
    params.set("status", status);
  }
  return apiRequest<Page<Driver>>(`/drivers?${params.toString()}`);
}

export function createDriver(payload: DriverCreatePayload): Promise<Driver> {
  return apiRequest<Driver>("/drivers", { method: "POST", body: payload });
}

export function updateDriver(driverId: string, payload: DriverUpdatePayload): Promise<Driver> {
  return apiRequest<Driver>(`/drivers/${driverId}`, { method: "PATCH", body: payload });
}

export function archiveDriver(driverId: string): Promise<void> {
  return apiRequest<void>(`/drivers/${driverId}`, { method: "DELETE" });
}

export function assignDriver(driverId: string, vehicleId: string): Promise<Driver> {
  return apiRequest<Driver>(`/drivers/${driverId}/assign`, {
    method: "POST",
    body: { vehicle_id: vehicleId },
  });
}

export function unassignDriver(driverId: string): Promise<void> {
  return apiRequest<void>(`/drivers/${driverId}/unassign`, { method: "POST" });
}

export interface ReportRangeParams {
  startDate: string;
  endDate: string;
  vehicleId?: string;
}

export function fetchDailyReport(params: ReportRangeParams): Promise<DailyMovementRow[]> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  if (params.vehicleId) query.set("vehicle_id", params.vehicleId);
  return apiRequest<DailyMovementRow[]>(`/reports/daily?${query.toString()}`);
}

export function fetchTripsReport(params: ReportRangeParams & { status?: string }): Promise<TripReportRow[]> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  if (params.vehicleId) query.set("vehicle_id", params.vehicleId);
  if (params.status) query.set("status", params.status);
  return apiRequest<TripReportRow[]>(`/reports/trips?${query.toString()}`);
}

export function fetchDistanceReport(params: ReportRangeParams): Promise<DistanceRow[]> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  if (params.vehicleId) query.set("vehicle_id", params.vehicleId);
  return apiRequest<DistanceRow[]>(`/reports/distance?${query.toString()}`);
}

export function fetchIdleReport(params: ReportRangeParams): Promise<IdleRow[]> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  if (params.vehicleId) query.set("vehicle_id", params.vehicleId);
  return apiRequest<IdleRow[]>(`/reports/idle?${query.toString()}`);
}

export function fetchOverspeedReport(params: ReportRangeParams): Promise<OverspeedRow[]> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  if (params.vehicleId) query.set("vehicle_id", params.vehicleId);
  return apiRequest<OverspeedRow[]>(`/reports/overspeed?${query.toString()}`);
}

export function fetchOfflineVehiclesReport(minutes = 30): Promise<OfflineVehicleRow[]> {
  return apiRequest<OfflineVehicleRow[]>(`/reports/offline-vehicles?minutes=${minutes}`);
}

export function fetchDeviceHealthReport(deviceId?: string): Promise<DeviceHealthRow[]> {
  const query = deviceId ? `?device_id=${deviceId}` : "";
  return apiRequest<DeviceHealthRow[]>(`/reports/device-health${query}`);
}

export function fetchFleetUtilizationReport(params: { startDate: string; endDate: string }): Promise<FleetUtilizationRow> {
  const query = new URLSearchParams({ start_date: params.startDate, end_date: params.endDate });
  return apiRequest<FleetUtilizationRow>(`/reports/fleet-utilization?${query.toString()}`);
}

export interface DeviceListParams {
  search?: string;
  status?: string;
  page?: number;
  pageSize?: number;
}

export function fetchDevices({
  search,
  status,
  page = 1,
  pageSize = 25,
}: DeviceListParams = {}): Promise<Page<Device>> {
  const params = new URLSearchParams();
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  if (search) {
    params.set("search", search);
  }
  if (status) {
    params.set("status", status);
  }
  return apiRequest<Page<Device>>(`/devices?${params.toString()}`);
}

export function createDevice(payload: DeviceCreatePayload): Promise<Device> {
  return apiRequest<Device>("/devices", { method: "POST", body: payload });
}

export function updateDevice(deviceId: string, payload: DevicePayload): Promise<Device> {
  return apiRequest<Device>(`/devices/${deviceId}`, { method: "PATCH", body: payload });
}

export function assignDevice(deviceId: string, vehicleId: string): Promise<Device> {
  return apiRequest<Device>(`/devices/${deviceId}/assign`, {
    method: "POST",
    body: { vehicle_id: vehicleId },
  });
}

export function unassignDevice(deviceId: string): Promise<void> {
  return apiRequest<void>(`/devices/${deviceId}/unassign`, { method: "POST" });
}

export function fetchDeviceAssignments(deviceId: string): Promise<DeviceAssignmentRead[]> {
  return apiRequest<DeviceAssignmentRead[]>(`/devices/${deviceId}/assignments`);
}

export function fetchDeviceHealth(deviceId: string): Promise<DeviceHealthResponse> {
  return apiRequest<DeviceHealthResponse>(`/devices/${deviceId}/health`);
}

export interface CctvCameraListParams {
  search?: string;
  status?: string;
  vehicleId?: string;
  page?: number;
  pageSize?: number;
}

export function fetchCctvCameras({
  search,
  status,
  vehicleId,
  page = 1,
  pageSize = 25,
}: CctvCameraListParams = {}): Promise<Page<CctvCamera>> {
  const params = new URLSearchParams();
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  if (search) {
    params.set("search", search);
  }
  if (status) {
    params.set("status", status);
  }
  if (vehicleId) {
    params.set("vehicle_id", vehicleId);
  }
  return apiRequest<Page<CctvCamera>>(`/cctv/cameras?${params.toString()}`);
}

export function createCctvCamera(payload: CctvCameraCreatePayload): Promise<CctvCamera> {
  return apiRequest<CctvCamera>("/cctv/cameras", { method: "POST", body: payload });
}

export function updateCctvCamera(
  cameraId: string,
  payload: CctvCameraPayload,
): Promise<CctvCamera> {
  return apiRequest<CctvCamera>(`/cctv/cameras/${cameraId}`, { method: "PATCH", body: payload });
}

export function archiveCctvCamera(cameraId: string): Promise<void> {
  return apiRequest<void>(`/cctv/cameras/${cameraId}`, { method: "DELETE" });
}

export function fetchCctvCameraLive(cameraId: string): Promise<CctvCameraLive> {
  return apiRequest<CctvCameraLive>(`/cctv/cameras/${cameraId}/live`);
}

export interface CctvRecordingListParams {
  cameraId?: string;
  vehicleId?: string;
  status?: string;
  from?: string;
  to?: string;
  page?: number;
  pageSize?: number;
}

export function fetchCctvRecordings({
  cameraId,
  vehicleId,
  status,
  from,
  to,
  page = 1,
  pageSize = 25,
}: CctvRecordingListParams = {}): Promise<Page<CctvRecording>> {
  const params = new URLSearchParams();
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  if (cameraId) {
    params.set("camera_id", cameraId);
  }
  if (vehicleId) {
    params.set("vehicle_id", vehicleId);
  }
  if (status) {
    params.set("status", status);
  }
  if (from) {
    params.set("from", from);
  }
  if (to) {
    params.set("to", to);
  }
  return apiRequest<Page<CctvRecording>>(`/cctv/recordings?${params.toString()}`);
}

export function createCctvRecording(payload: CctvRecordingPayload): Promise<CctvRecording> {
  return apiRequest<CctvRecording>("/cctv/recordings", { method: "POST", body: payload });
}

export function fetchRecordingPlayback(recordingId: string): Promise<CctvRecordingPlayback> {
  return apiRequest<CctvRecordingPlayback>(`/cctv/recordings/${recordingId}/playback`);
}

export function deleteCctvRecording(recordingId: string): Promise<void> {
  return apiRequest<void>(`/cctv/recordings/${recordingId}`, { method: "DELETE" });
}

export function fetchUsers(): Promise<CompanyUserRead[]> {
  return apiRequest<CompanyUserRead[]>("/users");
}

export function fetchRoles(): Promise<RoleRead[]> {
  return apiRequest<RoleRead[]>("/roles");
}

export function inviteUser(payload: UserInvitePayload): Promise<CompanyUserRead> {
  return apiRequest<CompanyUserRead>("/users/invite", { method: "POST", body: payload });
}

export function updateUser(
  userId: string,
  payload: UserUpdatePayload,
): Promise<CompanyUserRead> {
  return apiRequest<CompanyUserRead>(`/users/${userId}`, { method: "PATCH", body: payload });
}

export function removeUser(userId: string): Promise<void> {
  return apiRequest<void>(`/users/${userId}`, { method: "DELETE" });
}

export function fetchCompany(companyId: string): Promise<CompanyRead> {
  return apiRequest<CompanyRead>(`/companies/${companyId}`);
}

export function updateCompany(
  companyId: string,
  payload: CompanyUpdatePayload,
): Promise<CompanyRead> {
  return apiRequest<CompanyRead>(`/companies/${companyId}`, {
    method: "PATCH",
    body: payload,
  });
}

export function fetchCompanySettings(): Promise<CompanySettingsRead> {
  return apiRequest<CompanySettingsRead>("/company/settings");
}

export function updateCompanySettings(
  payload: CompanySettingsUpdatePayload,
): Promise<CompanySettingsRead> {
  return apiRequest<CompanySettingsRead>("/company/settings", {
    method: "PATCH",
    body: payload,
  });
}

export interface AlertListParams {
  status?: string;
  type?: string;
  page?: number;
  pageSize?: number;
}

export function fetchAlerts({
  status,
  type,
  page = 1,
  pageSize = 25,
}: AlertListParams = {}): Promise<Page<AlertRead>> {
  const params = new URLSearchParams();
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  if (status) {
    params.set("status", status);
  }
  if (type) {
    params.set("type", type);
  }
  return apiRequest<Page<AlertRead>>(`/alerts?${params.toString()}`);
}

export async function fetchRecentAlerts(pageSize = 25): Promise<AlertRead[]> {
  const result = await fetchAlerts({ pageSize });
  return result.items;
}

export function fetchAlert(alertId: string): Promise<AlertRead> {
  return apiRequest<AlertRead>(`/alerts/${alertId}`);
}

export function fetchAlertNotifications(alertId: string): Promise<NotificationRead[]> {
  return apiRequest<NotificationRead[]>(`/alerts/${alertId}/notifications`);
}

export function acknowledgeAlert(alertId: string): Promise<AlertRead> {
  return apiRequest<AlertRead>(`/alerts/${alertId}/acknowledge`, { method: "POST" });
}

export function resolveAlert(alertId: string): Promise<AlertRead> {
  return apiRequest<AlertRead>(`/alerts/${alertId}/resolve`, { method: "POST" });
}

export interface AlertRuleListParams {
  type?: string;
  isActive?: boolean;
  page?: number;
  pageSize?: number;
}

export function fetchAlertRules({
  type,
  isActive,
  page = 1,
  pageSize = 25,
}: AlertRuleListParams = {}): Promise<Page<AlertRuleRead>> {
  const params = new URLSearchParams();
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  if (type) {
    params.set("type", type);
  }
  if (isActive !== undefined) {
    params.set("is_active", String(isActive));
  }
  return apiRequest<Page<AlertRuleRead>>(`/alerts/rules?${params.toString()}`);
}

export function createAlertRule(payload: AlertRulePayload): Promise<AlertRuleRead> {
  return apiRequest<AlertRuleRead>("/alerts/rules", { method: "POST", body: payload });
}

export function updateAlertRule(
  ruleId: string,
  payload: AlertRulePayload,
): Promise<AlertRuleRead> {
  return apiRequest<AlertRuleRead>(`/alerts/rules/${ruleId}`, {
    method: "PATCH",
    body: payload,
  });
}

export function deleteAlertRule(ruleId: string): Promise<void> {
  return apiRequest<void>(`/alerts/rules/${ruleId}`, { method: "DELETE" });
}

export interface TripListParams {
  vehicleId?: string;
  status?: string;
  from?: string;
  to?: string;
  page?: number;
  pageSize?: number;
}

export function fetchTrips({
  vehicleId,
  status,
  from,
  to,
  page = 1,
  pageSize = 25,
}: TripListParams = {}): Promise<Page<TripRead>> {
  const params = new URLSearchParams();
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  if (vehicleId) {
    params.set("vehicle_id", vehicleId);
  }
  if (status) {
    params.set("status", status);
  }
  if (from) {
    params.set("from", from);
  }
  if (to) {
    params.set("to", to);
  }
  return apiRequest<Page<TripRead>>(`/trips?${params.toString()}`);
}

export function fetchTripDetail(tripId: string): Promise<TripDetailRead> {
  return apiRequest<TripDetailRead>(`/trips/${tripId}`);
}

export function createTrip(payload: TripCreatePayload): Promise<TripRead> {
  return apiRequest<TripRead>("/trips", { method: "POST", body: payload });
}

export function assignTrip(tripId: string, payload: TripAssignPayload): Promise<TripRead> {
  return apiRequest<TripRead>(`/trips/${tripId}/assign`, {
    method: "POST",
    body: payload,
  });
}

export function trackingWebSocketUrl(): string {
  const configured = (import.meta.env.VITE_WS_URL ?? "/ws/tracking").trim();
  if (/^wss?:\/\//i.test(configured)) {
    return configured;
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const path = configured.startsWith("/") ? configured : `/${configured}`;
  return `${protocol}//${window.location.host}${path}`;
}

export interface ReportExportCreatePayload {
  report_type: string;
  format?: "csv" | "json";
  start_date?: string;
  end_date?: string;
  vehicle_id?: string;
  geofence_id?: string;
}

export function createReportExport(payload: ReportExportCreatePayload): Promise<ReportExportRead> {
  return apiRequest<ReportExportRead>("/reports/export", { method: "POST", body: payload });
}

export function fetchReportExports(limit = 20): Promise<ReportExportRead[]> {
  return apiRequest<ReportExportRead[]>(`/reports/exports?limit=${limit}`);
}

export function retryReportExport(exportId: string): Promise<ReportExportRead> {
  return apiRequest<ReportExportRead>(`/reports/exports/${exportId}/retry`, { method: "POST" });
}

export async function downloadReportExport(exportId: string, filename: string): Promise<void> {
  const token = getAccessToken();
  const response = await fetch(`${API_BASE}/reports/exports/${exportId}/download`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!response.ok) {
    throw new ApiError(response.status, "request_failed", "Could not download export.");
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export interface GeofenceCreatePayload {
  name: string;
  description?: string | null;
  shape_type: "circle" | "polygon";
  center_latitude?: number | null;
  center_longitude?: number | null;
  radius_m?: number | null;
  polygon?: number[][] | null;
  vehicle_id?: string | null;
  is_active?: boolean;
}

export interface GeofenceEventsListParams {
  status?: string;
  vehicleId?: string;
  from?: string;
  to?: string;
  page?: number;
  pageSize?: number;
}

export interface GeofenceListParams {
  vehicleId?: string;
  page?: number;
  pageSize?: number;
}

export function fetchGeofences({
  vehicleId,
  page = 1,
  pageSize = 25,
}: GeofenceListParams = {}): Promise<Page<GeofenceRead>> {
  const params = new URLSearchParams();
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  if (vehicleId) {
    params.set("vehicle_id", vehicleId);
  }
  return apiRequest<Page<GeofenceRead>>(`/geofences?${params.toString()}`);
}

export async function fetchAllGeofences(): Promise<GeofenceRead[]> {
  const items: GeofenceRead[] = [];
  for (let page = 1; page <= 100; page += 1) {
    const result = await fetchGeofences({ page, pageSize: 100 });
    items.push(...result.items);
    if (items.length >= result.total || result.items.length < 100) {
      break;
    }
  }
  return items;
}

export function fetchGeofenceEvents({
  status,
  vehicleId,
  from,
  to,
  page = 1,
  pageSize = 25,
}: GeofenceEventsListParams = {}): Promise<Page<AlertRead>> {
  const params = new URLSearchParams();
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  if (status) {
    params.set("status", status);
  }
  if (vehicleId) {
    params.set("vehicle_id", vehicleId);
  }
  if (from) {
    params.set("from", from);
  }
  if (to) {
    params.set("to", to);
  }
  return apiRequest<Page<AlertRead>>(`/geofences/events?${params.toString()}`);
}

export function createGeofence(payload: GeofenceCreatePayload): Promise<GeofenceRead> {
  return apiRequest<GeofenceRead>("/geofences", { method: "POST", body: payload });
}

export function updateGeofence(geofenceId: string, payload: GeofenceCreatePayload): Promise<GeofenceRead> {
  return apiRequest<GeofenceRead>(`/geofences/${geofenceId}`, { method: "PATCH", body: payload });
}

export function deleteGeofence(geofenceId: string): Promise<void> {
  return apiRequest<void>(`/geofences/${geofenceId}`, { method: "DELETE" });
}
