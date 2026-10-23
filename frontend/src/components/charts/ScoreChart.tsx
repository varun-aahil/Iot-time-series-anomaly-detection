import { useMemo } from "react";
import type { Annotation, Data } from "plotly.js";
import type { HistoryRow, Incident, MachineInfo } from "@/api";
import { fmtNum, fromPlotTime, toPlotTime } from "@/lib/format";
import { thresholdMode } from "@/lib/monitor";
import { useChartColors } from "@/lib/theme";
import { Plot } from "./Plot";
import { baseLayout, bandLabels, bandShapes, readRange, type XRange } from "./layout";

type Props = {
  rows: HistoryRow[];
  incidents: Incident[];
  numbers: Map<string, number>;
  machine: MachineInfo | undefined;
  range: XRange;
  log: boolean;
  onRange: (r: XRange) => void;
  onSelectRow?: (row: HistoryRow) => void;
  onSelectIncident?: (i: Incident) => void;
  height?: number;
};

export function ScoreChart({ rows, incidents, numbers, machine, range, log, onRange, onSelectRow, onSelectIncident, height = 300 }: Props) {
  const c = useChartColors();
  const scored = useMemo(() => rows.filter((r) => r.score !== null), [rows]);
  const anomalies = useMemo(() => scored.filter((r) => r.is_anomaly), [scored]);
  const mode = thresholdMode(machine);
  const x = scored.map((r) => toPlotTime(r.timestamp));
  const last = scored[scored.length - 1];
  const dynFaint = mode === "static";
  const statFaint = mode === "dynamic";

  const data: Data[] = [
    { type: "scatter", mode: "lines", name: "Score", x, y: scored.map((r) => r.score), line: { color: c.score, width: 1.8 }, hovertemplate: "%{y:.3g}" },
    { type: "scatter", mode: "lines", name: "Dynamic threshold", x, y: scored.map((r) => r.threshold_dynamic), opacity: dynFaint ? 0.3 : 1, line: { color: c.dyn, width: 1.5, dash: dynFaint ? "dot" : "solid" }, hovertemplate: "%{y:.3g}" },
    { type: "scatter", mode: "lines", name: "Static threshold", x, y: scored.map((r) => r.threshold_static), opacity: statFaint ? 0.3 : 1, line: { color: c.stat, width: 1.5, dash: statFaint ? "dot" : "solid" }, hovertemplate: "%{y:.3g}" },
    {
      type: "scatter", mode: "markers", name: "Anomaly", x: anomalies.map((r) => toPlotTime(r.timestamp)), y: anomalies.map((r) => r.score),
      customdata: anomalies.map((r) => r.id), hovertemplate: "%{y:.3g}",
      marker: { color: c.anomaly, size: 9, symbol: "triangle-up", line: { width: 1, color: c.text } },
    },
  ];

  const thresholdLabels: Partial<Annotation>[] = [];
  if (last?.threshold_dynamic != null) thresholdLabels.push({ xref: "paper", x: 1, xanchor: "right", y: log ? Math.log10(last.threshold_dynamic) : last.threshold_dynamic, yanchor: "bottom", text: `dynamic ${fmtNum(last.threshold_dynamic)}`, showarrow: false, opacity: dynFaint ? 0.5 : 1, font: { size: 11, color: c.dyn, family: "IBM Plex Mono, monospace" } });
  if (last?.threshold_static != null) thresholdLabels.push({ xref: "paper", x: 1, xanchor: "right", y: log ? Math.log10(last.threshold_static) : last.threshold_static, yanchor: "top", text: `static ${fmtNum(last.threshold_static)}`, showarrow: false, opacity: statFaint ? 0.5 : 1, font: { size: 11, color: c.stat, family: "IBM Plex Mono, monospace" } });

  const labels = bandLabels(incidents, numbers, c);
  const base = baseLayout(c, "Anomaly score", range);

  const incidentAt = (t: number) => incidents.find((i) => t >= Date.parse(i.start) - 2500 && t <= Date.parse(i.end) + 2500);

  return (
    <Plot
      height={height}
      data={data}
      layout={{
        ...base,
        yaxis: { ...base.yaxis, type: log ? "log" : "linear", exponentformat: "e" },
        shapes: bandShapes(incidents, c),
        annotations: [...labels, ...thresholdLabels],
      }}
      onRelayout={(ev) => {
        const r = readRange(ev as Record<string, unknown>);
        if (r === "reset") onRange(null);
        else if (r) onRange(r);
      }}
      onClickAnnotation={(ev) => {
        const i = incidents[(ev as { index: number }).index];
        if (i && onSelectIncident) onSelectIncident(i);
      }}
      onClick={(ev) => {
        const p = ev.points.find((pt: { data: { name?: string }; customdata?: unknown }) => pt.data.name === "Anomaly");
        if (p && onSelectRow) {
          const row = anomalies.find((r) => r.id === p.customdata);
          if (row) return onSelectRow(row);
        }
        const first = ev.points[0];
        if (first && typeof first.x === "string" && onSelectIncident) {
          const i = incidentAt(fromPlotTime(first.x));
          if (i) onSelectIncident(i);
        }
      }}
    />
  );
}
