import { useEffect, useMemo, useState, type ReactNode } from "react";
import type { HistoryRow, Incident, MachineInfo } from "@/api";
import { ScoreChart } from "@/components/charts/ScoreChart";
import { SensorChart } from "@/components/charts/SensorChart";
import type { XRange } from "@/components/charts/layout";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { useIsWide } from "@/hooks/use-wide";
import { toPlotTime } from "@/lib/format";
import { MAX_SENSORS, NORMAL_RATIO, numberIncidents } from "@/lib/monitor";
import { Card, Segmented } from "./bits";
import { DiagnosticPanel, type Selection } from "./DiagnosticPanel";
import { IncidentList } from "./IncidentList";
import { SensorPicker } from "./SensorPicker";

type Props = {
  machine: MachineInfo | undefined;
  rows: HistoryRow[];
  incidents: Incident[];
  loading: boolean;
  emptyText?: string;
  top?: ReactNode;
  bottom?: ReactNode;
};

/** Sensors blamed (ratio >= 2) in the most recent anomalies, newest first. */
function blamedSensors(rows: HistoryRow[]) {
  const out: number[] = [];
  for (let i = rows.length - 1; i >= 0 && out.length < MAX_SENSORS; i--) {
    rows[i]!.root_causes?.forEach((c) => {
      if (c.ratio >= NORMAL_RATIO && out.length < MAX_SENSORS && !out.includes(c.sensor_index)) out.push(c.sensor_index);
    });
  }
  return out;
}

export function Workspace({ machine, rows, incidents, loading, emptyText = "No data yet for this machine.", top, bottom }: Props) {
  const wide = useIsWide();
  const [range, setRange] = useState<XRange>(null);
  const [selection, setSelection] = useState<Selection>(null);
  const [userPicked, setUserPicked] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [sensors, setSensors] = useState<number[]>([]);
  const [touchedSensors, setTouchedSensors] = useState(false);
  const [scale, setScale] = useState<"linear" | "log">("linear");

  useEffect(() => {
    setRange(null); setSelection(null); setUserPicked(false); setSensors([]); setTouchedSensors(false);
  }, [machine?.machine_id]);

  const blamed = useMemo(() => blamedSensors(rows), [rows]);
  useEffect(() => {
    if (!touchedSensors && !sensors.length && rows.length && machine) {
      setSensors(blamed.length ? blamed.slice(0, 4) : Array.from({ length: Math.min(4, machine.n_features) }, (_, i) => i));
    }
  }, [rows, machine, sensors.length, blamed, touchedSensors]);

  const numbers = useMemo(() => numberIncidents(incidents), [incidents]);
  const latestIncident = useMemo(() => [...incidents].sort((a, b) => b.start.localeCompare(a.start))[0], [incidents]);
  // Keep a picked incident fresh as live data extends it.
  const picked: Selection = selection?.kind === "incident" ? (() => {
    const fresh = incidents.find((i) => i.start === selection.incident.start);
    return fresh ? { kind: "incident", incident: fresh } : selection;
  })() : selection;
  const effective: Selection = userPicked ? picked : latestIncident ? { kind: "incident", incident: latestIncident } : null;

  const pick = (s: Selection) => {
    setSelection(s); setUserPicked(true);
    if (!wide) setSheetOpen(true);
  };

  const zoomTo = (i: Incident) => {
    const pad = Math.max(60_000, i.duration_seconds * 1000 * 2);
    setRange([toPlotTime(Date.parse(i.start) - pad), toPlotTime(Date.parse(i.end) + pad)]);
  };
  const selectIncident = (i: Incident) => { zoomTo(i); pick({ kind: "incident", incident: i }); };

  const empty = !loading && rows.length === 0;
  const diag = <DiagnosticPanel selection={effective} machine={machine} rows={rows} numbers={numbers} onShow={selectIncident} />;

  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_400px]">
      <div className="min-w-0 space-y-4">
        {top}
        <Card title="Anomaly score" actions={<Segmented label="Y axis scale" value={scale} onChange={setScale} options={[{ value: "linear", label: "Linear" }, { value: "log", label: "Log" }]} />}>
          {loading ? <Skeleton className="h-[300px] w-full" /> : empty ? <Empty text={emptyText} /> : (
            <ScoreChart rows={rows} incidents={incidents} numbers={numbers} machine={machine} range={range} log={scale === "log"} onRange={setRange} onSelectRow={(row) => pick({ kind: "row", row })} onSelectIncident={selectIncident} />
          )}
        </Card>
        <Card title="Sensors" actions={machine && <SensorPicker names={machine.feature_names} selected={sensors} blamed={blamed} onChange={(s) => { setTouchedSensors(true); setSensors(s); }} />}>
          {loading ? <Skeleton className="h-[260px] w-full" /> : empty ? <Empty text={emptyText} /> : machine && (
            sensors.length ? (
              <SensorChart rows={rows} featureNames={machine.feature_names} selected={sensors} incidents={incidents} numbers={numbers} range={range} onRange={setRange} onSelectIncident={selectIncident} />
            ) : <p className="py-16 text-center text-muted-foreground">Choose sensors to plot.</p>
          )}
        </Card>
        <Card title={`Incidents (${incidents.length})`}>
          {loading ? <Skeleton className="h-32 w-full" /> : (
            <IncidentList incidents={incidents} rows={rows} machine={machine} numbers={numbers} selectedStart={effective?.kind === "incident" ? effective.incident.start : null} onSelect={selectIncident} />
          )}
        </Card>
        {bottom}
      </div>
      {wide ? (
        <aside className="xl:sticky xl:top-20 xl:self-start">
          <Card title="Diagnosis">{diag}</Card>
        </aside>
      ) : (
        <Sheet open={sheetOpen} onOpenChange={setSheetOpen}>
          <SheetContent side="bottom" className="max-h-[80vh] overflow-y-auto">
            <SheetHeader><SheetTitle>Diagnosis</SheetTitle></SheetHeader>
            <div className="px-4 pb-6">{diag}</div>
          </SheetContent>
        </Sheet>
      )}
    </div>
  );
}

function Empty({ text }: { text: string }) {
  return <p className="py-16 text-center text-muted-foreground">{text}</p>;
}
