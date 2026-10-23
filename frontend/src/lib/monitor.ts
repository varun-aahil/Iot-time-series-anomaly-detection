import type { HistoryRow, Incident, MachineInfo } from "@/api";
import { fmtDuration, fmtNum, fmtRatio, fmtTime } from "./format";

/** Ratios below this are within normal range and are hidden/de-emphasised. */
export const NORMAL_RATIO = 2;
/** A sensor must reach this ratio to be called "the main driver". */
export const DRIVER_RATIO = 3;
export const MAX_SENSORS = 6;

export type ThresholdMode = "dynamic" | "static" | "both";
export function thresholdMode(m: MachineInfo | undefined): ThresholdMode {
  const t = m?.threshold_mode?.toLowerCase();
  if (t === "static") return "static";
  if (t === "dynamic" || !t) return "dynamic";
  return "both";
}

/** Threshold the machine actually compares against for this row. */
export function activeThreshold(row: Pick<HistoryRow, "threshold_dynamic" | "threshold_static"> | undefined, m: MachineInfo | undefined): number | null {
  const mode = thresholdMode(m);
  const dyn = row?.threshold_dynamic ?? null;
  const stat = row?.threshold_static ?? m?.threshold_static ?? null;
  if (mode === "dynamic") return dyn ?? stat;
  if (mode === "static") return stat ?? dyn;
  const vals = [dyn, stat].filter((v): v is number => v !== null);
  if (!vals.length) return null;
  return m?.threshold_mode?.toLowerCase() === "both" ? Math.max(...vals) : Math.min(...vals);
}

export type Severity = { ratio: number; level: "low" | "amber" | "red" };
export function severity(peak: number | null, threshold: number | null): Severity | null {
  if (peak === null || threshold === null || threshold <= 0) return null;
  const ratio = peak / threshold;
  return { ratio, level: ratio > 3 ? "red" : ratio >= 1 ? "amber" : "low" };
}

export function incidentSeverity(i: Incident, rows: HistoryRow[], m: MachineInfo | undefined) {
  const peakT = Date.parse(i.peak_time);
  let row: HistoryRow | undefined;
  let best = Infinity;
  for (const r of rows) {
    const d = Math.abs(Date.parse(r.timestamp) - peakT);
    if (d < best) { best = d; row = r; }
  }
  return severity(i.peak_score, activeThreshold(row, m));
}

/** Oldest incident = #1. Keyed by start timestamp. */
export function numberIncidents(incidents: Incident[]) {
  const map = new Map<string, number>();
  [...incidents].sort((a, b) => a.start.localeCompare(b.start)).forEach((i, k) => map.set(i.start, k + 1));
  return map;
}

/** Ongoing when the incident's end falls within the last 5 loaded rows. */
export function isOngoing(i: Incident, rows: HistoryRow[]) {
  if (!rows.length) return false;
  const cutoff = rows[Math.max(0, rows.length - 5)]!.timestamp;
  return Date.parse(i.end) >= Date.parse(cutoff);
}

export function incidentSummary(machineId: string, n: number | undefined, i: Incident, sev: Severity | null) {
  const sensors = i.top_sensors.filter((s) => s.mean_ratio >= NORMAL_RATIO).map((s) => `${s.sensor_name} ${fmtRatio(s.mean_ratio)}`).join(", ");
  return [
    `Machine: ${machineId}`,
    `Incident${n ? ` #${n}` : ""}: ${fmtTime(i.start)} to ${fmtTime(i.end)}`,
    `Duration: ${fmtDuration(i.duration_seconds)} (${i.n_points} points)`,
    `Peak score: ${fmtNum(i.peak_score)}${sev ? ` (${sev.ratio.toFixed(1)}x threshold)` : ""}`,
    `Top sensors: ${sensors || "none above normal range"}`,
  ].join("\n");
}

export type Preset = "15m" | "1h" | "6h" | "all";
export const PRESET_MS: Record<Preset, number> = { "15m": 15 * 60_000, "1h": 3600_000, "6h": 6 * 3600_000, all: Infinity };

export function filterByPreset<T extends { timestamp: string }>(rows: T[], p: Preset): T[] {
  if (p === "all" || !rows.length) return rows;
  const cutoff = Date.parse(rows[rows.length - 1]!.timestamp) - PRESET_MS[p];
  return rows.filter((r) => Date.parse(r.timestamp) >= cutoff);
}
