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
  status: string;
  assigned_device: AssignedDeviceSummary | null;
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
