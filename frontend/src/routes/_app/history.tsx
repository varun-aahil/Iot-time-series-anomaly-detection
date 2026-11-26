import { useMemo, useState } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { AlertTriangle, CheckCircle2, Download, Hourglass } from "lucide-react";
import type { HistoryRow, ModelType } from "@/api";
import { Card, MachineSelect, ModelSelect, Segmented } from "@/components/monitor/bits";
import { Workspace } from "@/components/monitor/Workspace";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { useHistorySearch, useMachines, useSelectedMachine, useSelectedModel } from "@/hooks/use-monitor";
import { fmtNum, fmtShortClock, fmtTime, tzName } from "@/lib/format";
import { Skeleton } from "@/components/ui/skeleton";

export const Route = createFileRoute("/_app/history")({
  head: () => ({
    meta: [
      { title: "History · IoT Anomaly Monitor" },
      { name: "description", content: "Browse past anomaly scores, incidents and sensor readings by date range." },
      { property: "og:title", content: "History · IoT Anomaly Monitor" },
      { property: "og:description", content: "Browse past anomaly scores, incidents and sensor readings by date range." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: History,
});

const PAGE = 25;
type HPreset = "1h" | "6h" | "24h" | "all";
const HPRESET_H: Record<Exclude<HPreset, "all">, number> = { "1h": 1, "6h": 6, "24h": 24 };
const toLocalInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

function statusOf(r: HistoryRow) {
  if (r.score === null) return { Icon: Hourglass, label: "Warming up", cls: "text-warmup" };
  if (r.is_anomaly) return { Icon: AlertTriangle, label: "Anomaly", cls: "text-anomaly" };
  return { Icon: CheckCircle2, label: "Normal", cls: "text-normal" };
}

function History() {
  const catalog = useMachines("lstm_autoencoder");
  const ids = useMemo(() => catalog.data?.map((m) => m.machine_id), [catalog.data]);
  const [machineId, setMachineId] = useSelectedMachine(ids);
  const baseMachine = catalog.data?.find((m) => m.machine_id === machineId);
  const [modelType, setModelType] = useSelectedModel(machineId, baseMachine);
  const machines = useMachines(modelType);
  const machine = machines.data?.find((m) => m.machine_id === machineId);
  const [start, setStart] = useState(() => toLocalInput(new Date(Date.now() - 6 * 3600_000)));
  const [end, setEnd] = useState(() => toLocalInput(new Date()));
  const [onlyAnom, setOnlyAnom] = useState(false);
  const [limit, setLimit] = useState("1000");
  const [page, setPage] = useState(0);
  const { data, loading, error, run } = useHistorySearch();

  const [preset, setPreset] = useState<HPreset | "">("");
  const apply = (s = start, e = end, selectedModel: ModelType = modelType) => {
    if (!machineId) return;
    setPage(0);
    run({
      machine_id: machineId,
      model_type: selectedModel,
      ...(s ? { start: new Date(s).toISOString() } : {}),
      ...(e ? { end: new Date(e).toISOString() } : {}),
      only_anomalies: onlyAnom, limit: Number(limit),
    });
  };
  const applyPreset = (p: HPreset) => {
    setPreset(p);
    const now = new Date();
    const s = p === "all" ? "" : toLocalInput(new Date(now.getTime() - HPRESET_H[p] * 3600_000));
    const e = p === "all" ? "" : toLocalInput(now);
    setStart(s); setEnd(e);
    apply(s, e);
  };

  const rows = data?.readings ?? [];
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const pageRows = [...rows].reverse().slice(page * PAGE, page * PAGE + PAGE);

  const exportCsv = () => {
    const lines = ["id,timestamp,score,threshold_dynamic,status,top_sensor"];
    rows.forEach((r) => lines.push([r.id, r.timestamp, r.score ?? "", r.threshold_dynamic ?? "", statusOf(r).label, r.root_causes?.[0]?.sensor_name ?? ""].join(",")));
    const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${machineId}-history.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">History</h1>
      <Card>
        <div className="flex flex-wrap items-end gap-4">
          <div className="space-y-1"><Label>Machine</Label>{catalog.data && <MachineSelect machines={catalog.data} value={machineId} onChange={setMachineId} />}</div>
          {machine && <div className="space-y-1"><Label>Model</Label><ModelSelect models={machine.available_models} value={modelType} onChange={(value) => { setModelType(value); apply(start, end, value); }} /></div>}
          <div className="space-y-1"><Label htmlFor="s">Start ({tzName()})</Label><Input id="s" type="datetime-local" className="h-11" value={start} onChange={(e) => { setPreset(""); setStart(e.target.value); }} /></div>
          <div className="space-y-1"><Label htmlFor="e">End ({tzName()})</Label><Input id="e" type="datetime-local" className="h-11" value={end} onChange={(e) => { setPreset(""); setEnd(e.target.value); }} /></div>
          <div className="space-y-1">
            <Label>Quick range</Label>
            <div><Segmented<HPreset | ""> label="Quick range" value={preset} onChange={(v) => v && applyPreset(v)} options={[{ value: "1h", label: "Last 1 h" }, { value: "6h", label: "6 h" }, { value: "24h", label: "24 h" }, { value: "all", label: "All" }]} /></div>
          </div>
          <div className="space-y-1">
            <Label>Row limit</Label>
            <Select value={limit} onValueChange={setLimit}>
              <SelectTrigger className="h-11 w-28"><SelectValue /></SelectTrigger>
              <SelectContent>{["100", "500", "1000", "5000"].map((v) => <SelectItem key={v} value={v} className="min-h-11">{v}</SelectItem>)}</SelectContent>
            </Select>
          </div>
          <label className="tap flex items-center gap-2 text-sm"><Switch checked={onlyAnom} onCheckedChange={setOnlyAnom} /> Only anomalies</label>
          <Button className="h-11 px-6" onClick={() => apply()} disabled={!machineId || loading}>Apply</Button>
        </div>
        {loading ? <Skeleton className="mt-3 h-5 w-80" /> : data && (
          <p className="mt-3 text-sm text-muted-foreground">
            {rows.length.toLocaleString()} rows
            {rows.length > 0 && <> · {fmtShortClock(rows[0]!.timestamp)} to {fmtShortClock(rows[rows.length - 1]!.timestamp)} ({tzName()})</>}
            {" "}· {data.incidents.length} incident{data.incidents.length === 1 ? "" : "s"}
            {rows.length >= Number(limit) && <span className="ml-1 font-medium text-warning">· Limit reached: narrow the range or raise the limit</span>}
          </p>
        )}
      </Card>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {!data && !loading ? (
        <p className="py-16 text-center text-muted-foreground">Choose a time range and press Apply.</p>
      ) : (
        <Workspace
          machine={machine}
          rows={rows}
          incidents={data?.incidents ?? []}
          loading={loading}
          emptyText="No data in this range"
          bottom={
            <Card title={`Readings (${rows.length})`} actions={<Button variant="outline" className="h-11" onClick={exportCsv} disabled={!rows.length}><Download /> Export CSV</Button>}>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead><tr className="eyebrow text-left"><th className="py-2">Time</th><th className="text-right">Score</th><th className="pl-4">Status</th><th>Top blamed sensor</th></tr></thead>
                  <tbody>
                    {pageRows.map((r) => {
                      const s = statusOf(r);
                      return (
                        <tr key={r.id} className="border-t">
                          <td className="py-2">{fmtTime(r.timestamp)}</td>
                          <td className="text-right font-mono">{fmtNum(r.score)}</td>
                          <td className="pl-4"><span className={`inline-flex items-center gap-1.5 ${s.cls}`}><s.Icon className="size-4" aria-hidden />{s.label}</span></td>
                          <td className="font-mono">{r.root_causes?.[0]?.sensor_name ?? "—"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div className="mt-3 flex items-center justify-end gap-2 text-sm">
                <Button variant="outline" className="h-11" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>Previous</Button>
                <span className="font-mono">{page + 1} / {pages}</span>
                <Button variant="outline" className="h-11" disabled={page >= pages - 1} onClick={() => setPage((p) => p + 1)}>Next</Button>
              </div>
            </Card>
          }
        />
      )}
    </div>
  );
}
