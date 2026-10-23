import { useMemo } from "react";
import type { Data } from "plotly.js";
import type { HistoryRow, Incident } from "@/api";
import { fromPlotTime, toPlotTime } from "@/lib/format";
import { sensorColor, useChartColors } from "@/lib/theme";
import { Plot } from "./Plot";
import { baseLayout, bandLabels, bandShapes, readRange, type XRange } from "./layout";

type Props = {
  rows: HistoryRow[];
  featureNames: string[];
  selected: number[];
  incidents: Incident[];
  numbers: Map<string, number>;
  range: XRange;
  onRange: (r: XRange) => void;
  onSelectIncident?: (i: Incident) => void;
  height?: number;
};

export function SensorChart({ rows, featureNames, selected, incidents, numbers, range, onRange, onSelectIncident, height = 260 }: Props) {
  const c = useChartColors();
  const withValues = useMemo(() => rows.filter((r) => r.values), [rows]);
  const x = useMemo(() => withValues.map((r) => toPlotTime(r.timestamp)), [withValues]);

  const data: Data[] = useMemo(() => {
    const lo = range ? fromPlotTime(range[0]) : -Infinity;
    const hi = range ? fromPlotTime(range[1]) : Infinity;
    const visible = withValues.filter((r) => {
      const t = Date.parse(r.timestamp);
      return t >= lo && t <= hi;
    });
    return selected.map((idx, k) => {
      const vis = visible.map((r) => (r.values![idx] ?? 0));
      const min = vis.length ? Math.min(...vis) : 0, max = vis.length ? Math.max(...vis) : 1;
      const span = max - min || 1;
      return {
        type: "scatter", mode: "lines", name: featureNames[idx] ?? `sensor_${idx}`, legendrank: k + 1,
        x,
        y: withValues.map((r) => ((r.values![idx] ?? 0) - min) / span),
        customdata: withValues.map((r) => (r.values![idx] ?? 0)),
        hovertemplate: "%{customdata:.4g}",
        line: { color: sensorColor(c.series, idx), width: 1.5 },
      } as Data;
    });
  }, [withValues, x, selected, range, featureNames, c]);

  return (
    <Plot
      height={height}
      data={data}
      layout={{ ...baseLayout(c, "Normalised (0–1, visible window)", range), legend: { orientation: "h", y: 1.18, x: 0, font: { size: 11 }, traceorder: "normal" }, shapes: bandShapes(incidents, c), annotations: bandLabels(incidents, numbers, c) }}
      onRelayout={(ev) => {
        const r = readRange(ev as Record<string, unknown>);
        if (r === "reset") onRange(null);
        else if (r) onRange(r);
      }}
      onClickAnnotation={(ev) => {
        const i = incidents[(ev as { index: number }).index];
        if (i && onSelectIncident) onSelectIncident(i);
      }}
    />
  );
}
