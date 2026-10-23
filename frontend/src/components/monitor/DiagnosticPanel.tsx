import { Copy, Stethoscope, ZoomIn } from "lucide-react";
import { toast } from "sonner";
import type { HistoryRow, Incident, MachineInfo } from "@/api";
import { ContributionChart } from "@/components/charts/ContributionChart";
import { Button } from "@/components/ui/button";
import { fmtDuration, fmtNum, fmtRatio, fmtTime } from "@/lib/format";
import { DRIVER_RATIO, NORMAL_RATIO, incidentSeverity, incidentSummary, type Severity } from "@/lib/monitor";
import { cn } from "@/lib/utils";

export type Selection = { kind: "incident"; incident: Incident } | { kind: "row"; row: HistoryRow } | null;

type Props = {
  selection: Selection;
  machine: MachineInfo | undefined;
  rows: HistoryRow[];
  numbers: Map<string, number>;
  onShow: (i: Incident) => void;
};

export function SeverityBadge({ sev }: { sev: Severity | null }) {
  if (!sev) return null;
  return (
    <span className={cn(
      "inline-flex items-center rounded-full border px-2 py-0.5 font-mono text-xs font-semibold",
      sev.level === "red" ? "border-anomaly/50 bg-anomaly/10 text-anomaly" : sev.level === "amber" ? "border-warning/50 bg-warning/10 text-warning" : "text-muted-foreground",
    )}>
      {sev.ratio.toFixed(1)}x threshold
    </span>
  );
}

function Headline({ name, ratio }: { name: string | undefined; ratio: number | undefined }) {
  return (
    <p className="mt-1 text-lg font-semibold leading-snug">
      {name && ratio !== undefined && ratio >= DRIVER_RATIO
        ? <><span className="font-mono">{name}</span> is the main driver: {fmtRatio(ratio)} above its normal error</>
        : "No single sensor stands out"}
    </p>
  );
}

function NormalNote({ n }: { n: number }) {
  if (!n) return null;
  return <p className="text-xs text-muted-foreground">{n} other sensor{n > 1 ? "s" : ""} within normal range (below {NORMAL_RATIO}x) hidden.</p>;
}

export function DiagnosticPanel({ selection, machine, rows, numbers, onShow }: Props) {
  if (!selection || (selection.kind === "row" && !selection.row.root_causes?.length)) {
    return (
      <div className="flex flex-col items-center gap-3 py-12 text-center text-muted-foreground">
        <Stethoscope className="size-8" aria-hidden />
        <p>Select an anomaly to see which sensors caused it.</p>
      </div>
    );
  }

  if (selection.kind === "incident") {
    const i = selection.incident;
    const n = numbers.get(i.start);
    const sev = incidentSeverity(i, rows, machine);
    const shown = i.top_sensors.filter((s) => s.mean_ratio >= NORMAL_RATIO);
    const copy = async () => {
      try {
        await navigator.clipboard.writeText(incidentSummary(machine?.machine_id ?? "unknown", n, i, sev));
        toast.success("Summary copied");
      } catch {
        toast.error("Couldn't copy to clipboard");
      }
    };
    return (
      <div className="space-y-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-semibold">Incident #{n ?? "?"}</p>
            <SeverityBadge sev={sev} />
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {fmtTime(i.start)} to {fmtTime(i.end)} · {fmtDuration(i.duration_seconds)} · peak <span className="font-mono">{fmtNum(i.peak_score)}</span>
          </p>
          <Headline name={shown[0]?.sensor_name} ratio={shown[0]?.mean_ratio} />
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => onShow(i)}><ZoomIn /> Show on chart</Button>
          <Button variant="outline" size="sm" onClick={copy}><Copy /> Copy summary</Button>
        </div>
        {shown.length > 0 && <ContributionChart items={shown.map((s) => ({ index: s.sensor_index, name: s.sensor_name, ratio: s.mean_ratio }))} />}
        {shown.length > 0 && (
          <table className="w-full text-sm">
            <thead><tr className="eyebrow text-left"><th className="py-1">Sensor</th><th className="text-right">Mean ratio</th><th className="text-right">Flagged rows</th></tr></thead>
            <tbody className="font-mono">
              {shown.map((s) => (
                <tr key={s.sensor_index} className="border-t"><td className="py-1.5">{s.sensor_name}</td><td className="text-right">{fmtRatio(s.mean_ratio)}</td><td className="text-right">{s.flagged_rows}</td></tr>
              ))}
            </tbody>
          </table>
        )}
        <NormalNote n={i.top_sensors.length - shown.length} />
      </div>
    );
  }

  const all = [...selection.row.root_causes!].sort((a, b) => b.ratio - a.ratio);
  const rc = all.filter((s) => s.ratio >= NORMAL_RATIO);
  return (
    <div className="space-y-4">
      <div>
        <p className="font-semibold">Anomalous reading · {fmtTime(selection.row.timestamp)}</p>
        <p className="mt-1 text-sm text-muted-foreground">Score <span className="font-mono">{fmtNum(selection.row.score)}</span></p>
        <Headline name={rc[0]?.sensor_name} ratio={rc[0]?.ratio} />
      </div>
      {rc.length > 0 && <ContributionChart items={rc.map((s) => ({ index: s.sensor_index, name: s.sensor_name, ratio: s.ratio, share: s.share }))} />}
      {rc.length > 0 && (
        <table className="w-full text-sm">
          <thead><tr className="eyebrow text-left"><th className="py-1">Sensor</th><th className="text-right">Error</th><th className="text-right">Normal</th><th className="text-right">Ratio</th></tr></thead>
          <tbody className="font-mono">
            {rc.map((s) => (
              <tr key={s.sensor_index} className="border-t"><td className="py-1.5">{s.sensor_name}</td><td className="text-right">{fmtNum(s.error)}</td><td className="text-right">{fmtNum(s.baseline_error)}</td><td className="text-right">{fmtRatio(s.ratio)}</td></tr>
            ))}
          </tbody>
        </table>
      )}
      <NormalNote n={all.length - rc.length} />
    </div>
  );
}
