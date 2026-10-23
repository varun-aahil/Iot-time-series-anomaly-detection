import type { Annotation, Layout, Shape } from "plotly.js";
import type { Incident } from "@/api";
import { toPlotTime, tzName } from "@/lib/format";
import type { useChartColors } from "@/lib/theme";

/** Visible x-window in Plotly local-time strings ("YYYY-MM-DD HH:mm:ss"). */
export type XRange = [string, string] | null;
type Colors = ReturnType<typeof useChartColors>;

function bandEdges(i: Incident) {
  const pad = i.start === i.end ? 2500 : 0;
  return { x0: toPlotTime(Date.parse(i.start) - pad), x1: toPlotTime(Date.parse(i.end) + pad) };
}

export function bandShapes(incidents: Incident[], c: Colors): Partial<Shape>[] {
  return incidents.map((i) => ({
    type: "rect", xref: "x", yref: "paper", y0: 0, y1: 1, ...bandEdges(i),
    fillcolor: c.band, line: { width: 0 }, layer: "below",
  }));
}

/** "#N" labels at the top of each band; clickable (captureevents). */
export function bandLabels(incidents: Incident[], numbers: Map<string, number>, c: Colors): Partial<Annotation>[] {
  return incidents.map((i) => {
    const { x0, x1 } = bandEdges(i);
    const mid = toPlotTime((Date.parse(i.start) + Date.parse(i.end)) / 2);
    return {
      x: x0 === x1 ? x0 : mid, xref: "x", y: 1, yref: "paper", yanchor: "bottom",
      text: `#${numbers.get(i.start) ?? "?"}`, showarrow: false, captureevents: true,
      font: { size: 11, color: c.anomaly, family: "IBM Plex Mono, monospace" },
      bgcolor: c.hoverBg, bordercolor: c.anomaly, borderwidth: 1, borderpad: 2,
    };
  });
}

export function baseLayout(c: Colors, yTitle: string, range: XRange): Partial<Layout> {
  return {
    paper_bgcolor: c.paper, plot_bgcolor: c.paper,
    font: { family: "IBM Plex Sans, sans-serif", color: c.text, size: 12 },
    margin: { l: 56, r: 16, t: 22, b: 44 },
    hovermode: "x unified",
    hoverlabel: { bgcolor: c.hoverBg, bordercolor: c.hoverBorder, font: { color: c.hoverText, family: "IBM Plex Mono, monospace", size: 12 } },
    showlegend: true,
    legend: { orientation: "h", y: 1.18, x: 0, font: { size: 11 } },
    xaxis: {
      type: "date", tickformat: "%H:%M", hoverformat: "%b %d, %H:%M:%S",
      title: { text: `Time (${tzName()})`, font: { size: 11 } },
      gridcolor: c.grid, linecolor: c.grid,
      ...(range ? { range, autorange: false } : { autorange: true }),
    },
    yaxis: { title: { text: yTitle, font: { size: 11 } }, gridcolor: c.grid, zerolinecolor: c.grid },
    uirevision: "keep",
  };
}

export function readRange(ev: Readonly<Record<string, unknown>>): XRange | "reset" | undefined {
  if (ev["xaxis.autorange"]) return "reset";
  const a = ev["xaxis.range[0]"], b = ev["xaxis.range[1]"];
  if (typeof a === "string" && typeof b === "string") return [a, b];
  const r = ev["xaxis.range"];
  if (Array.isArray(r) && typeof r[0] === "string") return [r[0], r[1] as string];
  return undefined;
}
