import { useMemo, useRef, useState, type KeyboardEvent } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";
import type { HistoryRow, Incident, MachineInfo } from "@/api";
import { fmtDuration, fmtNum, fmtRatio, fmtTime } from "@/lib/format";
import { NORMAL_RATIO, incidentSeverity, isOngoing } from "@/lib/monitor";
import { cn } from "@/lib/utils";
import { SeverityBadge } from "./DiagnosticPanel";

type SortKey = "start" | "peak" | "duration";
type Props = {
  incidents: Incident[];
  rows: HistoryRow[];
  machine: MachineInfo | undefined;
  numbers: Map<string, number>;
  selectedStart: string | null;
  onSelect: (i: Incident) => void;
};

export function IncidentList({ incidents, rows, machine, numbers, selectedStart, onSelect }: Props) {
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "start", desc: true });
  const refs = useRef<(HTMLTableRowElement | null)[]>([]);

  const sorted = useMemo(() => {
    const val = (i: Incident) => (sort.key === "start" ? Date.parse(i.start) : sort.key === "peak" ? (i.peak_score ?? 0) : i.duration_seconds);
    return [...incidents].sort((a, b) => (sort.desc ? val(b) - val(a) : val(a) - val(b)));
  }, [incidents, sort]);

  if (!sorted.length) return <p className="py-6 text-center text-sm text-muted-foreground">No incidents in this window.</p>;

  const onKey = (e: KeyboardEvent, k: number) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      refs.current[Math.min(sorted.length - 1, Math.max(0, k + (e.key === "ArrowDown" ? 1 : -1)))]?.focus();
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onSelect(sorted[k]!);
    }
  };

  const Th = ({ k, children, right }: { k?: SortKey; children: string; right?: boolean }) => {
    const active = k && sort.key === k;
    return (
      <th scope="col" className={cn("py-2 pr-3 font-semibold", right && "text-right")} aria-sort={active ? (sort.desc ? "descending" : "ascending") : undefined}>
        {k ? (
          <button type="button" className="inline-flex items-center gap-1 rounded uppercase outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring" onClick={() => setSort((s) => ({ key: k, desc: s.key === k ? !s.desc : true }))}>
            {children}{active && (sort.desc ? <ArrowDown className="size-3" /> : <ArrowUp className="size-3" />)}
          </button>
        ) : children}
      </th>
    );
  };

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="eyebrow text-left">
            <Th>Incident</Th><Th k="start">Start</Th><Th k="duration" right>Duration</Th><Th right>Points</Th><Th k="peak" right>Peak</Th><Th>Severity</Th><Th>Sensors</Th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((i, k) => {
            const sel = selectedStart === i.start;
            const ongoing = isOngoing(i, rows);
            return (
              <tr
                key={i.start}
                ref={(el) => { refs.current[k] = el; }}
                tabIndex={0}
                aria-selected={sel}
                onClick={() => onSelect(i)}
                onKeyDown={(e) => onKey(e, k)}
                className={cn("cursor-pointer border-t outline-none transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring", sel && "bg-anomaly-soft")}
              >
                <td className="py-2.5 pr-3 font-mono font-semibold">
                  #{numbers.get(i.start)}
                  {ongoing && <span className="ml-2 inline-flex items-center gap-1 font-sans text-xs font-medium text-anomaly"><span className="size-2 animate-pulse rounded-full bg-anomaly" aria-hidden />Ongoing</span>}
                </td>
                <td className="whitespace-nowrap pr-3">{fmtTime(i.start)}</td>
                <td className="pr-3 text-right font-mono">{fmtDuration(i.duration_seconds)}</td>
                <td className="pr-3 text-right font-mono">{i.n_points}</td>
                <td className="pr-3 text-right font-mono">{fmtNum(i.peak_score)}</td>
                <td className="pr-3"><SeverityBadge sev={incidentSeverity(i, rows, machine)} /></td>
                <td>
                  <span className="flex flex-wrap gap-1">
                    {i.top_sensors.slice(0, 3).map((s) => (
                      <span key={s.sensor_index} className={cn("rounded border px-1.5 py-0.5 font-mono text-xs", s.mean_ratio < NORMAL_RATIO && "border-dashed text-muted-foreground opacity-60")}>
                        {s.sensor_name} · {fmtRatio(s.mean_ratio)}
                      </span>
                    ))}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
