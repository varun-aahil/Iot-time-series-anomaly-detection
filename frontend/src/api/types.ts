export type SensorContribution = {
  sensor_index: number;
  sensor_name: string;
  error: number;
  baseline_error: number;
  ratio: number;
  share: number;
};

export type HistoryRow = {
  id: number;
  timestamp: string;
  values: number[] | null;
  raw_error: number | null;
  score: number | null;
  threshold_dynamic: number | null;
  threshold_static: number | null;
  is_anomaly: boolean;
  root_causes: SensorContribution[] | null;
};

export type IncidentSensor = {
  sensor_index: number;
  sensor_name: string;
  mean_ratio: number;
  flagged_rows: number;
};

export type Incident = {
  id: number;
  start: string;
  end: string;
  duration_seconds: number;
  n_points: number;
  peak_score: number | null;
  peak_time: string;
  top_sensors: IncidentSensor[];
};

export type HistoryResponse = {
  machine_id: string;
  count: number;
  last_id: number | null;
  readings: HistoryRow[];
  incidents: Incident[];
};

export type MachineInfo = {
  machine_id: string;
  n_features: number;
  seq_len: number;
  feature_names: string[];
  threshold_static: number;
  threshold_mode: string;
  ema_alpha: number;
  k: number;
  dyn_window: number;
  rows_seen: number;
  score_config?: ScoreConfig | null;
};

export type ScoreConfig = {
  clip_margin?: number;
  tail?: number;
  normalize?: boolean | string;
  topk?: number;
};

export type TokenResponse = {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  username: string;
  role: string;
};

export type Me = { username: string; role: string };

export type HistoryParams = {
  machine_id: string;
  start?: string;
  end?: string;
  after_id?: number;
  limit?: number;
  only_anomalies?: boolean;
  include_values?: boolean;
};

export class ApiError extends Error {
  status: number | null;
  constructor(message: string, status: number | null) {
    super(message);
    this.status = status;
  }
}
