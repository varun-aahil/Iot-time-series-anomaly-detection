import { useEffect, useMemo, useRef, useState } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { LoaderCircle, Play, Square } from "lucide-react";
import { toast } from "sonner";
import { api, ApiError, USE_MOCK, type ModelType } from "@/api";
import { Card, MachineSelect, ModelSelect, Segmented, StatusBadge, type MachineStatus } from "@/components/monitor/bits";
import { ModelInfo } from "@/components/monitor/ModelInfo";
import { Workspace } from "@/components/monitor/Workspace";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { useAnomalyAlert } from "@/hooks/use-anomaly-alert";
import { useLiveHistory, useMachines, useSelectedMachine, useSelectedModel } from "@/hooks/use-monitor";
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

const STREAM_OFFSET_PREFIX = "iot-monitor-stream-offset:";

function readStreamOffset(machineId: string): number {
  try {
    const raw = window.localStorage.getItem(`${STREAM_OFFSET_PREFIX}${machineId}`);
    const parsed = raw === null ? 0 : Number.parseInt(raw, 10);
    return Number.isFinite(parsed) && parsed >= 0 ? parsed : 0;
  } catch {
    return 0;
  }
}

function writeStreamOffset(machineId: string, offset: number): void {
  try {
    window.localStorage.setItem(`${STREAM_OFFSET_PREFIX}${machineId}`, String(Math.max(0, offset)));
  } catch {
    // Ignore storage errors in restricted browser contexts.
  }
}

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
  const catalog = useMachines("lstm_autoencoder");
  const ids = useMemo(() => catalog.data?.map((m) => m.machine_id), [catalog.data]);
  const [machineId, setMachineId] = useSelectedMachine(ids);
  const baseMachine = catalog.data?.find((m) => m.machine_id === machineId);
  const [modelType, setModelType] = useSelectedModel(machineId, baseMachine);
  const machines = useMachines(modelType);
  const [live, setLive] = useState(true);
  const [preset, setPreset] = useState<Preset>("all");
  const { rows: allRows, incidents: allIncidents, status, error, lastUpdate } = useLiveHistory(machineId, modelType, live);
  const machine = machines.data?.find((m) => m.machine_id === machineId) ?? baseMachine;
  const now = useNow(1000);
  const announce = useAnomalyAlert(machineId, allRows);
  const replaying = useRef(false);
  const replayRunId = useRef(0);
  const replayWake = useRef<(() => void) | null>(null);
  const [replay, setReplay] = useState<{ active: boolean; sent: number; alerts: number; message: string | null }>({
    active: false, sent: 0, alerts: 0, message: null,
  });

  useEffect(() => () => {
    replaying.current = false;
    replayRunId.current += 1;
    replayWake.current?.();
  }, []);
  useEffect(() => {
    replaying.current = false;
    replayRunId.current += 1;
    replayWake.current?.();
    setReplay({ active: false, sent: 0, alerts: 0, message: null });
  }, [machineId, modelType]);

  const startReplay = async () => {
    if (!machineId || !machine || USE_MOCK || replaying.current) return;
    const fallbackRows = allRows.filter((row): row is typeof row & { values: number[] } => Array.isArray(row.values));
    const runId = ++replayRunId.current;
    const chunkSize = 10;
    const tickMs = 1000;
    const rowStepMs = tickMs / chunkSize;
    const maxRetries = 5;
    const sleepInterruptible = (ms: number) =>
      new Promise<void>((resolve) => {
        let done = false;
        const finish = () => {
          if (done) return;
          done = true;
          clearTimeout(timer);
          if (replayWake.current === finish) replayWake.current = null;
          resolve();
        };
        const timer = setTimeout(finish, ms);
        replayWake.current = finish;
      });
    let offset = readStreamOffset(machineId);
    let useDatasetStream = true;
    let fallbackCursor = 0;
    let sentCount = 0;
    let alertCount = 0;
    let prevLastTs = 0;
    let retries = 0;
    let finished = false;
    let finishMessage: string | null = null;
    replaying.current = true;
    setLive(true);
    setPreset("15m");
    setReplay({ active: true, sent: 0, alerts: 0, message: `Starting sequential stream for ${machineId}…` });
    try {
      while (replaying.current && replayRunId.current === runId) {
        try {
          let batchValues: number[][];
          let activeMessage: string;
          let reachedEnd = false;
          let nextDatasetOffset: number | null = null;

          if (useDatasetStream) {
            try {
              let page = await api.streamSource(machineId, offset, chunkSize);
              if (!replaying.current || replayRunId.current !== runId) break;
              if (sentCount === 0 && page.readings.length === 0 && page.total_rows > 0) {
                offset = 0;
                writeStreamOffset(machineId, 0);
                page = await api.streamSource(machineId, 0, chunkSize);
                if (!replaying.current || replayRunId.current !== runId) break;
              }
              if (page.readings.length === 0) {
                finished = true;
                finishMessage = `No dataset rows available for ${machineId}.`;
                break;
              }
              batchValues = page.readings;
              reachedEnd = !page.has_more;
              nextDatasetOffset = page.has_more ? page.next_offset : 0;
              activeMessage = `Streaming ${machineId} sequentially (rows ${(page.offset + 1).toLocaleString()}–${page.next_offset.toLocaleString()} of ${page.total_rows.toLocaleString()}). Click Stop replay to pause.`;
            } catch (err) {
              if (err instanceof ApiError && err.status === 404 && sentCount === 0) {
                useDatasetStream = false;
                if (fallbackRows.length < machine.seq_len) {
                  finished = true;
                  finishMessage = `Dataset stream unavailable and need at least ${machine.seq_len} saved sensor rows to replay; found ${fallbackRows.length}.`;
                  break;
                }
                continue;
              }
              throw err;
            }
          } else {
            const slice = fallbackRows.slice(fallbackCursor, fallbackCursor + chunkSize);
            if (slice.length === 0) {
              finished = true;
              break;
            }
            batchValues = slice.map((row) => row.values);
            const nextCursor = fallbackCursor + slice.length;
            reachedEnd = nextCursor >= fallbackRows.length;
            activeMessage = `Streaming ${fallbackRows.length} stored rows sequentially (${nextCursor}/${fallbackRows.length}; no loop). Click Stop replay to end.`;
          }

          const batchStart = Math.max(Date.now(), prevLastTs + rowStepMs);
          prevLastTs = batchStart + (batchValues.length - 1) * rowStepMs;
          const response = await api.predict({
            machine_id: machineId,
            model_type: modelType,
            readings: batchValues,
            timestamps: batchValues.map((_, i) => new Date(batchStart + i * rowStepMs).toISOString()),
            reset: sentCount === 0,
            persist: true,
          });
          if (!replaying.current || replayRunId.current !== runId) break;
          if (nextDatasetOffset !== null) {
            offset = nextDatasetOffset;
            writeStreamOffset(machineId, nextDatasetOffset);
          } else {
            fallbackCursor += batchValues.length;
          }
          sentCount += batchValues.length;
          alertCount += response.n_anomalies;
          retries = 0;
          setReplay({ active: true, sent: sentCount, alerts: alertCount, message: activeMessage });
          if (sentCount % (chunkSize * 4) === 0) void machines.refetch();
          if (reachedEnd) {
            finished = true;
            break;
          }
          await sleepInterruptible(tickMs);
        } catch (err) {
          if (!replaying.current || replayRunId.current !== runId) break;
          const fatal = err instanceof ApiError && err.status !== null && err.status >= 400 && err.status < 500 && err.status !== 429;
          if (fatal || retries >= maxRetries) throw err;
          retries += 1;
          setReplay((current) => ({ ...current, message: `Connection hiccup — retrying stream (${retries}/${maxRetries})…` }));
          await sleepInterruptible(1000 * retries);
        }
      }
      if (replayRunId.current === runId) {
        const defaultEndMessage = finished
          ? `${useDatasetStream ? "Dataset stream complete" : "Saved-data stream complete"} · ${sentCount.toLocaleString()} rows sent · ${alertCount} anomalies flagged.${useDatasetStream ? " Next run starts from row 1." : ""}`
          : `Stream paused · ${sentCount.toLocaleString()} rows sent · ${alertCount} anomalies flagged.`;
        setReplay((current) => ({ ...current, active: false, message: finishMessage ?? defaultEndMessage }));
      }
    } catch (e) {
      if (replayRunId.current === runId) {
        const msg = e instanceof Error ? e.message : "Replay failed.";
        toast.error(msg);
        setReplay((current) => ({ ...current, active: false, message: `Stream stopped on error: ${msg}` }));
      }
    } finally {
      if (replayRunId.current === runId) {
        replaying.current = false;
        void machines.refetch();
      }
    }
  };

  const stopReplay = () => {
    replaying.current = false;
    replayWake.current?.();
  };

  const rows = useMemo(() => filterByPreset(allRows, preset), [allRows, preset]);
  const incidents = useMemo(() => {
    if (preset === "all" || !allRows.length) return allIncidents;
    const cutoff = Date.parse(allRows[allRows.length - 1]!.timestamp) - PRESET_MS[preset];
    return allIncidents.filter((i) => Date.parse(i.end) >= cutoff);
  }, [allIncidents, allRows, preset]);

  const scored = useMemo(() => rows.filter((r) => r.score !== null), [rows]);
  const latest = scored[scored.length - 1];
  const lastAnomaly = [...scored].reverse().find((r) => r.is_anomaly);
  const newestRow = rows[rows.length - 1];
  const machineStatus: MachineStatus = !newestRow
    ? (machine?.rows_seen === 0 ? "waiting" : machine?.stream_ready ? "missing" : "warmup")
    : newestRow.score === null
      ? (machine?.stream_ready ? "missing" : "warmup")
      : !scored.length ? "warmup" : scored.slice(-5).some((r) => r.is_anomaly) ? "anomaly" : "normal";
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
        {catalog.data && <MachineSelect machines={catalog.data} value={machineId} onChange={setMachineId} />}
        {machine && <ModelSelect models={machine.available_models} value={modelType} onChange={(value: ModelType) => setModelType(value)} />}
        <ModelInfo machine={machine} />
        <Button variant="outline" className="h-11" disabled={replay.active || USE_MOCK || !machine} onClick={startReplay}>
          {replay.active ? <LoaderCircle className="animate-spin" /> : <Play />}
          {replay.active ? `${replay.sent} rows` : "Replay saved data"}
        </Button>
        {replay.active && <Button variant="outline" className="h-11" onClick={stopReplay}><Square /> Stop replay</Button>}
        <Segmented label="Time range" value={preset} onChange={setPreset} options={PRESETS} />
        <LiveToggle live={live} onToggle={() => setLive((l) => !l)} />
        <StatusBadge
          status={machineStatus}
          detail={machineStatus === "anomaly" && lastAnomaly
            ? fmtAgo(Date.parse(lastAnomaly.timestamp), now)
            : machineStatus === "waiting" ? "no sensor rows received"
            : machineStatus === "warmup" && machine ? machine.warmup_remaining > 0 ? `${machine.warmup_remaining} rows to first score` : "waiting for sensor data"
              : machineStatus === "missing" ? newestRow ? "rows received, but no scores saved" : "ready, waiting for sensor data" : undefined}
          sub={lastIncident ? `Last incident ${fmtAgo(Date.parse(lastIncident.end), now)}` : undefined}
        />
      </div>
      {machines.isError && <p role="alert" className="text-sm text-destructive">Couldn't load machines. Retrying…</p>}
      {(replay.message || USE_MOCK) && <p role="status" className="text-sm text-muted-foreground">{USE_MOCK ? "Replay requires the real API; turn VITE_USE_MOCK off." : replay.message}</p>}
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
