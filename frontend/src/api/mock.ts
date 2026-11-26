import {
  ApiError,
  type HistoryParams,
  type HistoryResponse,
  type HistoryRow,
  type Incident,
  type MachineInfo,
  type Me,
  type ModelType,
  type PredictRequest,
  type PredictResponse,
  type SensorContribution,
  type StreamSourceResponse,
  type TokenResponse,
} from "./types";

const WARMUP = 49;
const STEP_MS = 5000;
const scales = [1, 40, 0.05, 220, 12, 3, 900, 0.8];
const offsets = [20, 300, 0.5, 1500, 60, 10, 4000, 2];

type MachineState = { info: MachineInfo; rows: HistoryRow[]; ema: number; t0: number; scale: number; spikes: { at: number; sensor: number; len: number }[] };

/** Demo fleet: exercises dynamic/static/either modes, 38 sensors and tiny (~0.01) scores. */
const FLEET: Record<string, { n: number; scale: number; mode: string; static: number; score_config?: MachineInfo["score_config"] }> = {
  "press-line-01": { n: 8, scale: 1, mode: "dynamic", static: 4.5 },
  "pump-station-02": { n: 8, scale: 1, mode: "either", static: 4.5 },
  "turbine-hall-03": { n: 38, scale: 0.004, mode: "static", static: 4.5 * 0.004, score_config: { clip_margin: 3, tail: 10, normalize: true, topk: 3 } },
};

const machines = new Map<string, MachineState>();

function rand(seed: number) {
  const x = Math.sin(seed * 12.9898) * 43758.5453;
  return x - Math.floor(x);
}

function makeRow(m: MachineState, id: number, t0: number): HistoryRow {
  const seed = m.info.machine_id.length * 31 + id;
  const spike = m.spikes.find((s) => id >= s.at && id < s.at + s.len);
  const N = m.info.n_features;
  const names = m.info.feature_names;
  const values = Array.from({ length: N }, (_, j) => {
    let v = Math.sin(id / (9 + j * 2) + j) * 0.6 + Math.cos(id / 23 + j) * 0.3 + (rand(seed + j) - 0.5) * 0.15;
    if (spike && spike.sensor === j) v += 2.5 + rand(seed) * 0.8;
    if (spike && (spike.sensor + 3) % N === j) v += 0.6;
    return +(offsets[j % 8]! + v * scales[j % 8]!).toFixed(4);
  });
  const ts = new Date(t0 + id * STEP_MS).toISOString();
  m.info.rows_seen = id + 1;
  if (id < WARMUP) {
    return { id, model_type: "lstm_autoencoder", timestamp: ts, values, raw_error: null, score: null, threshold_dynamic: null, threshold_static: null, is_anomaly: false, root_causes: null };
  }
  const base = 0.18 + rand(seed + 99) * 0.08;
  const raw = spike ? base * (8 + rand(seed + 7) * 6) : base;
  const unit = raw * 10;
  m.ema = m.ema * 0.95 + Math.min(unit, 3) * 0.05;
  const score = +(unit * m.scale).toPrecision(5);
  const thrDyn = +((m.ema * 1.9 + 0.6) * m.scale).toPrecision(5);
  const thrStatic = m.info.threshold_static;
  const mode = m.info.threshold_mode;
  const is_anomaly = mode === "static" ? score > thrStatic : mode === "either" ? score > Math.min(thrDyn, thrStatic) : score > thrDyn;
  let root_causes: SensorContribution[] | null = null;
  if (is_anomaly && spike) {
    const errs = Array.from({ length: N }, (_, j) => {
      const baseline = 0.01 + rand(j + 3) * 0.01;
      let e = baseline * (0.8 + rand(seed + j * 5) * 0.6);
      if (j === spike.sensor) e = baseline * (60 + rand(seed) * 30);
      if (j === (spike.sensor + 3) % N) e = baseline * (6 + rand(seed + 2) * 4);
      return { j, e, baseline };
    });
    const total = errs.reduce((s, x) => s + x.e, 0);
    root_causes = errs
      .map(({ j, e, baseline }) => ({
        sensor_index: j,
        sensor_name: names[j]!,
        error: +e.toFixed(5),
        baseline_error: +baseline.toFixed(5),
        ratio: +(e / baseline).toFixed(2),
        share: +(e / total).toFixed(4),
      }))
      .sort((a, b) => b.ratio - a.ratio)
      .slice(0, 5);
  }
  return { id, model_type: "lstm_autoencoder", timestamp: ts, values, raw_error: +raw.toFixed(5), score, threshold_dynamic: thrDyn, threshold_static: thrStatic, is_anomaly, root_causes };
}

function ensure(id: string): MachineState {
  const existing = machines.get(id);
  if (existing) return existing;
  const idx = Object.keys(FLEET).indexOf(id);
  const cfg = FLEET[id]!;
  const N = cfg.n;
  const info: MachineInfo = {
    machine_id: id, model_type: "lstm_autoencoder",
    available_models: [
      { model_type: "lstm_autoencoder", label: "LSTM Autoencoder", available: true, reason: null },
      { model_type: "omnianomaly", label: "OmniAnomaly", available: false, reason: "Train and export this model for the machine first." },
    ],
    n_features: N, seq_len: 50, feature_names: Array.from({ length: N }, (_, i) => `sensor_${i}`), threshold_static: cfg.static,
    threshold_mode: cfg.mode, ema_alpha: 0.05, k: 3, dyn_window: 200, rows_seen: 0, warmup_remaining: 0, stream_ready: true,
    ...(cfg.score_config ? { score_config: cfg.score_config } : {}),
  };
  const t0 = Date.now() - 400 * STEP_MS;
  const m: MachineState = {
    info, rows: [], ema: 2.2, t0, scale: cfg.scale,
    spikes: [
      { at: 160 + idx * 20, sensor: idx === 0 ? 7 : idx === 2 ? 23 : 2, len: 9 },
      { at: 310 + idx * 15, sensor: idx === 0 ? 3 : idx === 2 ? 31 : 5, len: 7 },
      // press-line-01 starts with an ongoing incident at the live edge.
      ...(idx === 0 ? [{ at: 393, sensor: 1, len: 14 }] : []),
      { at: 470, sensor: 1, len: 6 },
      { at: 620, sensor: 6 % N, len: 8 },
    ],
  };
  for (let i = 0; i < 400; i++) m.rows.push(makeRow(m, i, t0));
  machines.set(id, m);
  return m;
}

function grow(m: MachineState) {
  const n = 1 + Math.floor(Math.random() * 3);
  for (let i = 0; i < n; i++) m.rows.push(makeRow(m, m.rows.length, m.t0));
  const lastSpike = Math.max(...m.spikes.map((s) => s.at));
  if (lastSpike < m.rows.length) {
    m.spikes.push({ at: m.rows.length + 60 + Math.floor(Math.random() * 60), sensor: Math.floor(Math.random() * m.info.n_features), len: 7 });
  }
}

function buildIncidents(rows: HistoryRow[]): Incident[] {
  const out: Incident[] = [];
  let cur: HistoryRow[] = [];
  const flush = () => {
    if (!cur.length) return;
    const start = cur[0]!, end = cur[cur.length - 1]!;
    const peak = cur.reduce((a, b) => ((b.score ?? 0) > (a.score ?? 0) ? b : a));
    const agg = new Map<number, { name: string; sum: number; n: number }>();
    cur.forEach((r) => r.root_causes?.forEach((c) => {
      const a = agg.get(c.sensor_index) ?? { name: c.sensor_name, sum: 0, n: 0 };
      a.sum += c.ratio; a.n += 1; agg.set(c.sensor_index, a);
    }));
    out.push({
      id: out.length + 1, start: start.timestamp, end: end.timestamp,
      duration_seconds: (Date.parse(end.timestamp) - Date.parse(start.timestamp)) / 1000,
      n_points: cur.length, peak_score: peak.score, peak_time: peak.timestamp,
      top_sensors: [...agg.entries()]
        .map(([i, a]) => ({ sensor_index: i, sensor_name: a.name, mean_ratio: +(a.sum / a.n).toFixed(2), flagged_rows: a.n }))
        .sort((a, b) => b.mean_ratio - a.mean_ratio).slice(0, 3),
    });
    cur = [];
  };
  let lastId = -10;
  rows.forEach((r) => {
    if (!r.is_anomaly) return;
    if (r.id - lastId > 3) flush();
    cur.push(r); lastId = r.id;
  });
  flush();
  return out;
}

const delay = <T,>(v: T, ms = 250) => new Promise<T>((r) => setTimeout(() => r(v), ms));

export const mockApi = {
  async login(username: string, password: string): Promise<TokenResponse> {
    await delay(null, 500);
    if (!username || password !== "demo") throw new ApiError("Incorrect username or password", 401);
    return { access_token: `mock.${btoa(username)}`, token_type: "bearer", expires_in: 3600, username, role: "operator" };
  },
  async logout() { await delay(null, 100); },
  async me(): Promise<Me> {
    const t = window.localStorage.getItem("iot-monitor-token");
    if (!t?.startsWith("mock.")) throw new ApiError("Unauthorized", 401);
    return delay({ username: atob(t.slice(5)), role: "operator" }, 150);
  },
  async machines(): Promise<MachineInfo[]> {
    return delay(Object.keys(FLEET).map((id) => ({ ...ensure(id).info })));
  },
  async history(p: HistoryParams): Promise<HistoryResponse> {
    if (!(p.machine_id in FLEET)) throw new ApiError("Unknown machine", 404);
    const m = ensure(p.machine_id);
    const modelType: ModelType = p.model_type ?? "lstm_autoencoder";
    if (modelType !== "lstm_autoencoder") throw new ApiError("OmniAnomaly is not available in mock mode", 404);
    if (p.after_id !== undefined) grow(m);
    const limit = p.limit ?? 500;
    let rows = m.rows;
    if (p.start) rows = rows.filter((r) => r.timestamp >= p.start!);
    if (p.end) rows = rows.filter((r) => r.timestamp <= p.end!);
    if (p.only_anomalies) rows = rows.filter((r) => r.is_anomaly);
    if (p.after_id !== undefined) rows = rows.filter((r) => r.id > p.after_id!).slice(0, limit);
    else rows = rows.slice(-limit);
    const incidents = buildIncidents(p.after_id !== undefined ? m.rows.slice(-2000) : rows);
    const readings = p.include_values === false ? rows.map((r) => ({ ...r, values: null })) : rows;
    return delay({
      machine_id: m.info.machine_id, model_type: modelType, count: readings.length,
      last_id: readings.length ? readings[readings.length - 1]!.id : (p.after_id ?? null),
      readings, incidents,
    });
  },
  async streamSource(_machineId: string, _offset = 0, _limit = 10): Promise<StreamSourceResponse> {
    throw new ApiError("Streaming dataset source is disabled in mock mode", 501);
  },
  async predict(_body: PredictRequest): Promise<PredictResponse> {
    throw new ApiError("Prediction is disabled in mock mode", 501);
  },
};
