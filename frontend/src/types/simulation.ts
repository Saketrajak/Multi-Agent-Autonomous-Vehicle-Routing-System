export interface WeatherState {
  city: string;
  condition: string;
  temp_c: number;
  visibility_m: number;
  road_friction: number;
  rain_mm: number;
  braking_multiplier: number;
  source: string;
}

export interface VehicleState {
  id: string;
  name: string;
  role: "ego_av" | "cooperative_av" | "emergency" | "traffic";
  lat: number;
  lng: number;
  heading_deg: number;
  speed_kmh: number;
  target_speed_kmh: number;
  goal_lat: number;
  goal_lng: number;
  color: string;
  status: string;
  ttc_s: number;
  stopping_distance_m: number;
  sensor_range_m: number;
  sensor_degraded: boolean;
  planned_path: [number, number][]; // [lat, lng][]
  last_decision: string;
  route_source: string;
}

export interface Obstacle {
  id: string;
  kind: string;
  lat: number;
  lng: number;
  radius_m: number;
}

export interface RouteInfo {
  start_name: string;
  end_name: string;
  start_lat: number;
  start_lng: number;
  end_lat: number;
  end_lng: number;
  distance_km: number;
  duration_min: number;
  roads: string[];
}

export interface DecisionPopup {
  id: number;
  title: string;
  what_it_did: string;
  why_it_did: string;
  vehicle_id: string;
  severity: "info" | "warning" | "critical";
  apis_used: string[];
  timestamp: string;
}

export interface SimSnapshot {
  center: { lat: number; lng: number; name: string };
  route_info?: RouteInfo;
  latest_decision_popup?: DecisionPopup | null;
  scenario: string;
  running: boolean;
  tick: number;
  weather: WeatherState;
  vehicles: VehicleState[];
  obstacles: Obstacle[];
}

export interface AgentTrace {
  cycle_id: number;
  timestamp: string;
  trigger_reason?: string;
  steps: string[];
  vetoed: boolean;
  llm_summary?: string;
  llm_provider?: string;
  groq_cross_check?: string;
  sk_status?: string;
}

export interface BusEvent {
  topic: string;
  source: string;
  payload: Record<string, unknown>;
  timestamp: string;
}

export interface MCPCall {
  tool_name: string;
  arguments: Record<string, unknown>;
  latency_ms: number;
  status: string;
  timestamp: string;
  result_preview: string;
}
