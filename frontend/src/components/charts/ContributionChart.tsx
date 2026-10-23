import { fmtRatio } from "@/lib/format";
import { sensorColor, useChartColors } from "@/lib/theme";
import { Plot } from "./Plot";

export function ContributionChart({ items }: { items: { index: number; name: string; ratio: number; share?: number }[] }) {
  const c = useChartColors();
  const sorted = [...items].sort((a, b) => a.ratio - b.ratio);
  return (
    <Plot
      height={Math.max(120, sorted.length * 34 + 40)}
      data={[{
        type: "bar", orientation: "h",
        y: sorted.map((i) => i.name), x: sorted.map((i) => i.ratio),
        text: sorted.map((i) => (i.share !== undefined ? `${fmtRatio(i.ratio)} · ${(i.share * 100).toFixed(0)}%` : fmtRatio(i.ratio))),
        textposition: "outside", cliponaxis: false,
        marker: { color: sorted.map((i) => sensorColor(c.series, i.index)) },
        hovertemplate: "%{y}: %{x:.3g}x normal<extra></extra>",
      }]}
      layout={{
        paper_bgcolor: c.paper, plot_bgcolor: c.paper,
        font: { family: "IBM Plex Sans, sans-serif", color: c.text, size: 12 },
        hoverlabel: { bgcolor: c.hoverBg, bordercolor: c.hoverBorder, font: { color: c.hoverText, family: "IBM Plex Mono, monospace" } },
        margin: { l: 80, r: 72, t: 4, b: 32 }, showlegend: false,
        xaxis: { title: { text: "× normal error", font: { size: 11 } }, gridcolor: c.grid },
        yaxis: { automargin: true },
      }}
      config={{ displayModeBar: false, responsive: true }}
    />
  );
}
