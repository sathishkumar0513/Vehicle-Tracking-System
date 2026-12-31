export interface UserMe {
  id: string;
  email: string;
  full_name: string;
  phone: string | null;
  is_platform_admin: boolean;
  last_login_at: string | null;
}

export interface MembershipSummary {
  company_id: string;
  company_name: string;
  company_code: string;
  company_status: string;
  membership_id: string;
  role: string;
  status: string;
}

export interface AuthResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: UserMe;
  memberships: MembershipSummary[];
  active_company_id: string | null;
  permissions: string[];
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface AssignedDeviceSummary {
  device_id: string;
  imei: string;
  protocol: string;
  status: string;
}

export interface Vehicle {
  id: string;
  registration_number: string;
  category_code: string;
  category_name: string;
  manufacturer: string | null;
  model: string | null;
  year: number | null;
  fuel_type: string | null;
  chassis_number: string | null;
  engine_number: string | null;
  registration_expiry: string | null;
  insurance_expiry: string | null;
  fitness_expiry: string | null;
  status: string;
  odometer_km: string | number | null;
  assigned_device: AssignedDeviceSummary | null;
  created_at: string;
  updated_at: string;
}

export interface VehicleCategoryRead {
  code: string;
  name: string;
  description: string | null;
  default_speed_limit_kmh: number | null;
}

export interface VehiclePayload {
  registration_number: string;
  category: string;
  manufacturer: string | null;
  model: string | null;
  year: number | null;
  fuel_type: string | null;
  chassis_number: string | null;
  engine_number: string | null;
  registration_expiry: string | null;
  insurance_expiry: string | null;
  fitness_expiry: string | null;
  status: string;
  odometer_km: number | null;
}

export interface CurrentPositionRead {
  vehicle_id: string;
  registration_number: string;
  category_code: string;
  device_id: string;
  fix_time: string;
  latitude: number;
  longitude: number;
  speed_kmh: number | null;
  course: number | null;
  ignition: boolean | null;
  motion: boolean | null;
  status: string;
  last_received_at: string;
}

export interface AlertRead {
  id: string;
  vehicle_id: string | null;
  registration_number: string | null;
  device_id: string | null;
  trip_id: string | null;
  rule_id: string | null;
  alert_type: string;
  severity: string;
  status: string;
  occurred_at: string;
  position_id: string | null;
  message: string;
  details: Record<string, unknown>;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface NotificationDeliveryLogRead {
  id: string;
  channel: string;
  provider: string;
  attempt: number;
  status: string;
  provider_message_id: string | null;
  error: string | null;
  attempted_at: string;
  created_at: string;
}

export interface NotificationRead {
  id: string;
  alert_id: string;
  channel: string;
  status: string;
  attempts: number;
  last_error: string | null;
  sent_at: string | null;
  created_at: string;
  updated_at: string;
  delivery_logs: NotificationDeliveryLogRead[];
}

export interface AlertRuleRead {
  id: string;
  name: string;
  description: string | null;
  alert_type: string;
  severity: string;
  vehicle_id: string | null;
  vehicle_registration_number: string | null;
  geofence_ids: string[];
  geofence_names: string[];
  inactive_geofence_ids: string[];
  deleted_geofence_ids: string[];
  threshold: Record<string, unknown>;
  cooldown_seconds: number;
  is_active: boolean;
  created_by: string | null;
  updated_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface AlertRulePayload {
  name: string;
  description: string | null;
  alert_type: string;
  severity: string;
  vehicle_id: string | null;
  geofence_ids: string[];
  threshold: Record<string, number>;
  cooldown_seconds: number;
  is_active: boolean;
}

export interface LivePosition {
  latitude: number;
  longitude: number;
  fixTime: string;
  speedKmh: number | null;
  ignition: boolean | null;
  status: string;
}

export interface WsPositionMessage {
  type: "position";
  vehicle_id: string;
  fix_time: string;
  latitude: number;
  longitude: number;
  speed_kmh: number | null;
  course: number | null;
  ignition: boolean | null;
  status: string;
}

export interface WsAlertMessage {
  type: "alert";
  id: string;
  vehicle_id: string | null;
  alert_type: string;
  severity: string;
  status: string;
  occurred_at: string;
  message: string;
  details: Record<string, unknown>;
}

export interface TripRead {
  id: string;
  vehicle_id: string;
  registration_number: string;
  device_id: string | null;
  driver_id: string | null;
  driver_name: string | null;
  status: string;
  start_time: string;
  end_time: string | null;
  start_position_id: string | null;
  end_position_id: string | null;
  start_address: string | null;
  end_address: string | null;
  distance_km: number;
  duration_seconds: number | null;
  moving_seconds: number | null;
  stoppage_seconds: number | null;
  avg_speed_kmh: number | null;
  max_speed_kmh: number | null;
  created_at: string;
  updated_at: string;
}

export interface TripPointRead {
  id: string;
  sequence: number;
  position_id: string;
  fix_time: string;
  latitude: number;
  longitude: number;
  speed_kmh: number | null;
  ignition: boolean | null;
}

export interface TripEventRead {
  id: string;
  event_type: string;
  occurred_at: string;
  position_id: string | null;
  details: Record<string, unknown>;
}

export interface TripDetailRead extends TripRead {
  points: TripPointRead[];
  events: TripEventRead[];
}

export interface TripCreatePayload {
  vehicle_id: string;
  driver_id: string | null;
  start_time: string;
  end_time: string;
}

export interface TripAssignPayload {
  vehicle_id?: string;
  driver_id?: string | null;
}

export interface AssignedVehicleSummary {
  vehicle_id: string;
  registration_number: string;
  category_code: string;
}

export interface Device {
  id: string;
  imei: string;
  protocol: string;
  manufacturer: string | null;
  model: string | null;
  firmware_version: string | null;
  sim_number: string | null;
  sim_operator: string | null;
  apn: string | null;
  status: string;
  last_communication_at: string | null;
  traccar_registered: boolean;
  assigned_vehicle: AssignedVehicleSummary | null;
  assigned_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DevicePayload {
  protocol: string;
  manufacturer: string | null;
  model: string | null;
  firmware_version: string | null;
  sim_number: string | null;
  sim_operator: string | null;
  apn: string | null;
  status: string;
}

export interface DeviceCreatePayload extends DevicePayload {
  imei: string;
}

export interface DeviceAssignmentRead {
  id: string;
  device_id: string;
  vehicle_id: string;
  vehicle_registration_number: string;
  assigned_at: string;
  unassigned_at: string | null;
  assigned_by: string | null;
  unassigned_by: string | null;
  is_active: boolean;
  note: string | null;
}

export interface DeviceHealthRead {
  recorded_at: string;
  online: boolean | null;
  last_communication_at: string | null;
  battery_voltage: string | number | null;
  external_power: boolean | null;
  gps_fix: boolean | null;
  satellites: number | null;
  signal_strength: number | null;
}

export interface DeviceHealthResponse {
  latest: DeviceHealthRead | null;
  recent: DeviceHealthRead[];
}

export interface CompanyUserRead {
  user_id: string;
  email: string;
  full_name: string;
  phone: string | null;
  is_active: boolean;
  membership_id: string;
  role: string;
  status: string;
  joined_at: string | null;
  last_login_at: string | null;
}

export interface UserInvitePayload {
  email: string;
  role: string;
  full_name: string | null;
  password: string | null;
  phone: string | null;
}

export interface UserUpdatePayload {
  role: string;
  status: string;
  full_name: string;
  phone: string;
}

export interface RoleRead {
  code: string;
  name: string;
  description: string | null;
  permissions: string[];
}

export interface CctvCamera {
  id: string;
  vehicle_id: string;
  registration_number: string | null;
  name: string;
  channel: number;
  position: string;
  status: string;
  stream_url: string;
  stream_protocol: string;
  resolution: string | null;
  fps: number | null;
  recording_enabled: boolean;
  last_seen_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CctvCameraPayload {
  name: string;
  channel: number;
  position: string;
  status: string;
  stream_url: string;
  stream_protocol: string;
  resolution: string | null;
  fps: number | null;
  recording_enabled: boolean;
}

export interface CctvCameraCreatePayload extends CctvCameraPayload {
  vehicle_id: string;
}

export interface CctvCameraLive {
  camera_id: string;
  vehicle_id: string;
  registration_number: string | null;
  name: string;
  status: string;
  stream_protocol: string;
  stream_url: string;
  relayed: boolean;
  expires_in_seconds: number | null;
  available: boolean;
}

export interface CctvRecording {
  id: string;
  camera_id: string;
  camera_name: string;
  vehicle_id: string;
  registration_number: string | null;
  started_at: string;
  ended_at: string | null;
  duration_seconds: number | null;
  file_size_bytes: number | null;
  storage_path: string | null;
  playback_url: string | null;
  format: string;
  trigger: string;
  status: string;
  created_at: string;
}

export interface CctvRecordingPayload {
  camera_id: string;
  started_at: string;
  ended_at: string | null;
  playback_url: string | null;
  trigger: string;
}

export interface CctvRecordingPlayback {
  recording_id: string;
  format: string;
  playback_url: string | null;
  storage_path: string | null;
  available: boolean;
}

export interface Driver {
  id: string;
  full_name: string;
  phone: string | null;
  license_number: string | null;
  license_expiry: string | null;
  status: string;
  notes: string | null;
  vehicle_id: string | null;
  vehicle_registration_number: string | null;
  created_at: string;
  updated_at: string;
}

export interface DriverCreatePayload {
  full_name: string;
  phone: string | null;
  license_number: string | null;
  license_expiry: string | null;
  status: string;
  notes: string | null;
}

export interface DriverUpdatePayload {
  full_name: string | null;
  phone: string | null;
  license_number: string | null;
  license_expiry: string | null;
  status: string | null;
  notes: string | null;
}

export interface DailyMovementRow {
  report_date: string;
  vehicle_id: string;
  registration_number: string;
  distance_km: number;
  duration_seconds: number;
  moving_seconds: number;
  stoppage_seconds: number;
  trips_count: number;
  max_speed_kmh: number | null;
}

export interface TripReportRow {
  trip_id: string;
  vehicle_id: string;
  registration_number: string;
  status: string;
  start_time: string;
  end_time: string | null;
  distance_km: number;
  duration_seconds: number | null;
  moving_seconds: number | null;
  stoppage_seconds: number | null;
  avg_speed_kmh: number | null;
  max_speed_kmh: number | null;
}

export interface DistanceRow {
  vehicle_id: string;
  registration_number: string;
  distance_km: number;
  trips_count: number;
  duration_seconds: number;
}

export interface IdleRow {
  vehicle_id: string;
  registration_number: string;
  idle_seconds: number;
  moving_seconds: number;
  distance_km: number;
}

export interface OverspeedRow {
  alert_id: string;
  vehicle_id: string | null;
  registration_number: string | null;
  occurred_at: string;
  speed_kmh: number | null;
  threshold_kmh: number | null;
  message: string;
}

export interface OfflineVehicleRow {
  vehicle_id: string;
  registration_number: string;
  device_id: string | null;
  last_communication_at: string | null;
  minutes_offline: number | null;
}

export interface DeviceHealthRow {
  device_id: string;
  imei: string;
  vehicle_id: string | null;
  registration_number: string | null;
  recorded_at: string;
  online: boolean | null;
  gps_fix: boolean | null;
  satellites: number | null;
  signal_strength: number | null;
  battery_voltage: number | null;
}

export interface FleetUtilizationRow {
  total_vehicles: number;
  active_vehicles: number;
  vehicles_with_trips: number;
  total_distance_km: number;
  total_trips: number;
  total_duration_seconds: number;
}

export interface AlertFeedItem {
  id: string;
  vehicleId: string | null;
  registrationNumber: string | null;
  alertType: string;
  severity: string;
  status: string;
  occurredAt: string;
  message: string;
  isNew: boolean;
}

export interface CompanyRead {
  id: string;
  name: string;
  code: string;
  email: string | null;
  phone: string | null;
  address: string | null;
  status: string;
  timezone: string;
  created_at: string;
  updated_at: string;
}

export interface CompanyUpdatePayload {
  name?: string | null;
  email?: string | null;
  phone?: string | null;
  address?: string | null;
  timezone?: string | null;
}

export interface CompanySettingsRead {
  tenant_id: string;
  timezone: string;
  distance_unit: string;
  speed_unit: string;
  currency: string;
  offline_threshold_minutes: number;
  overspeed_threshold_kmh: string | number | null;
  stoppage_threshold_minutes: number;
  updated_at: string;
}

export interface CompanySettingsUpdatePayload {
  timezone?: string | null;
  distance_unit?: string | null;
  speed_unit?: string | null;
  currency?: string | null;
  offline_threshold_minutes?: number | null;
  overspeed_threshold_kmh?: number | null;
  stoppage_threshold_minutes?: number | null;
}

export interface ReportExportRead {
  id: string;
  report_type: string;
  format: string;
  status: string;
  parameters: Record<string, unknown>;
  created_at: string;
  completed_at: string | null;
  expires_at: string | null;
  error: string | null;
  download_url: string | null;
}

export interface GeofenceRead {
  id: string;
  name: string;
  description: string | null;
  shape_type: string;
  center_latitude: number | null;
  center_longitude: number | null;
  radius_m: number | null;
  polygon: number[][] | null;
  vehicle_id: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}
