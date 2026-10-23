import { useMemo, useState } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { Play } from "lucide-react";
import { Card, MachineSelect, Segmented, StatusBadge, type MachineStatus } from "@/components/monitor/bits";
import { ModelInfo } from "@/components/monitor/ModelInfo";
import { Workspace } from "@/components/monitor/Workspace";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { useAnomalyAlert } from "@/hooks/use-anomaly-alert";
import { useLiveHistory, useMachines, useSelectedMachine } from "@/hooks/use-monitor";
import { useNow } from "@/hooks/use-now";
import { fmtAgo, fmtNum, fmtTime } from "@/lib/format";
import { activeThreshold, filterByPreset, PRESET_MS, type Preset } from "@/lib/monitor";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/_app/")({
  head: () => ({
    meta: [
      { title: "Live Monitor · IoT Anomaly Monitor" },
      { name: "description", content: "Live anomaly scores, thresholds and root-cause sensors for every machine." },
      { property: "og:title", content: "Live Monitor · IoT Anomaly Monitor" },
      { property: "og:description", content: "Live anomaly scores, thresholds and root-cause sensors for every machine." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: LiveMonitor,
});

const PRESETS: { value: Preset; label: string }[] = [
  { value: "15m", label: "15 min" }, { value: "1h", label: "1 h" }, { value: "6h", label: "6 h" }, { value: "all", label: "All loaded" },
];

function LiveToggle({ live, onToggle }: { live: boolean; onToggle: () => void }) {
  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>
          <Button variant="outline" className="h-11 min-w-28" aria-pressed={live} onClick={onToggle}>
            {live ? (
              <><span className="relative flex size-2.5"><span className="absolute inline-flex size-full animate-ping rounded-full bg-normal opacity-75" /><span className="relative inline-flex size-2.5 rounded-full bg-normal" /></span> Live</>
            ) : (
              <><Play className="text-warning" /> Paused</>
            )}
          </Button>
        </TooltipTrigger>
        <TooltipContent>{live ? "Click to pause live updates" : "Click to resume live updates"}</TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}

function LiveMonitor() {
  const machines = useMachines();
  const ids = useMemo(() => machines.data?.map((m) => m.machine_id), [machines.data]);
  const [machineId, setMachineId] = useSelectedMachine(ids);
  const [live, setLive] = useState(true);
  const [preset, setPreset] = useState<Preset>("all");
  const { rows: allRows, incidents: allIncidents, status, error, lastUpdate } = useLiveHistory(machineId, live);
  const machine = machines.data?.find((m) => m.machine_id === machineId);
  const now = useNow(1000);
  const announce = useAnomalyAlert(machineId, allRows);

  const rows = useMemo(() => filterByPreset(allRows, preset), [allRows, preset]);
  const incidents = useMemo(() => {
    if (preset === "all" || !allRows.length) return allIncidents;
    const cutoff = Date.parse(allRows[allRows.length - 1]!.timestamp) - PRESET_MS[preset];
    return allIncidents.filter((i) => Date.parse(i.end) >= cutoff);
  }, [allIncidents, allRows, preset]);

  const scored = useMemo(() => rows.filter((r) => r.score !== null), [rows]);
  const latest = scored[scored.length - 1];
  const lastAnomaly = [...scored].reverse().find((r) => r.is_anomaly);
  const machineStatus: MachineStatus = !scored.length ? "warmup" : scored.slice(-5).some((r) => r.is_anomaly) ? "anomaly" : "normal";
  const lastIncident = [...allIncidents].sort((a, b) => b.start.localeCompare(a.start))[0];

  const thr = activeThreshold(latest, machine);
  const pct = latest?.score != null && thr ? (latest.score / thr) * 100 : null;
  const barCls = pct === null ? "bg-muted" : pct > 100 ? "bg-anomaly" : pct >= 70 ? "bg-warning" : "bg-normal";
  const flagged = rows.filter((r) => r.is_anomaly).length;

  return (
    <div className="space-y-4">
      <div aria-live="assertive" className="sr-only">{announce}</div>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="mr-auto text-2xl font-semibold">Live Monitor</h1>
        {machines.data && <MachineSelect machines={machines.data} value={machineId} onChange={setMachineId} />}
        <ModelInfo machine={machine} />
        <Segmented label="Time range" value={preset} onChange={setPreset} options={PRESETS} />
        <LiveToggle live={live} onToggle={() => setLive((l) => !l)} />
        <StatusBadge
          status={machineStatus}
          detail={machineStatus === "anomaly" && lastAnomaly ? fmtAgo(Date.parse(lastAnomaly.timestamp), now) : undefined}
          sub={lastIncident ? `Last incident ${fmtAgo(Date.parse(lastIncident.end), now)}` : undefined}
        />
      </div>
      {machines.isError && <p role="alert" className="text-sm text-destructive">Couldn't load machines. Retrying…</p>}
      <Workspace
        machine={machine}
        rows={rows}
        incidents={incidents}
        loading={status === "loading" || !machine}
        top={
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Card className={latest?.is_anomaly ? "border-anomaly" : undefined}>
              <p className="eyebrow">Score vs threshold</p>
              <p className={cn("mt-1 font-mono text-2xl font-semibold", pct !== null && pct > 100 && "text-anomaly")}>{pct === null ? "—" : `${Math.round(pct)}%`}</p>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden><div className={cn("h-full rounded-full transition-all", barCls)} style={{ width: `${Math.min(100, pct ?? 0)}%` }} /></div>
              <p className="mt-1 font-mono text-xs text-muted-foreground">{latest ? `${fmtNum(latest.score)} / ${fmtNum(thr)}` : "—"}</p>
            </Card>
            <Card>
              <p className="eyebrow">In window</p>
              <p className="mt-1 text-lg font-semibold"><span className="font-mono">{flagged}</span> flagged point{flagged === 1 ? "" : "s"} · <span className="font-mono">{incidents.length}</span> incident{incidents.length === 1 ? "" : "s"}</p>
            </Card>
            <Card>
              <p className="eyebrow">Rows monitored</p>
              <p className="mt-1 font-mono text-2xl font-semibold">{machine ? machine.rows_seen.toLocaleString() : "—"}</p>
            </Card>
            <Card className={error ? "border-anomaly" : undefined}>
              <p className="eyebrow">Last update</p>
              {error ? (
                <p role="alert" className="mt-1 text-lg font-semibold text-anomaly">Disconnected, retrying</p>
              ) : (
                <p className="mt-1 font-mono text-2xl font-semibold" title={lastUpdate ? fmtTime(lastUpdate.toISOString()) : undefined}>
                  {lastUpdate ? fmtAgo(lastUpdate.getTime(), now) : "—"}
                </p>
              )}
            </Card>
          </div>
        }
      />
    </div>
  );
}
