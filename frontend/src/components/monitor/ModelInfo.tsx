import { Info } from "lucide-react";
import type { MachineInfo } from "@/api";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { fmtNum } from "@/lib/format";

function Row({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="border-t py-2 first:border-t-0">
      <div className="flex justify-between gap-3 text-sm"><span className="font-medium">{label}</span><span className="font-mono">{value}</span></div>
      <p className="text-xs text-muted-foreground">{hint}</p>
    </div>
  );
}

export function ModelInfo({ machine }: { machine: MachineInfo | undefined }) {
  if (!machine) return null;
  const sc = machine.score_config;
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="outline" className="h-11"><Info /> Model</Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="max-h-[70vh] w-80 overflow-y-auto">
        <p className="mb-2 font-semibold">How <span className="font-mono">{machine.machine_id}</span> is scored</p>
        <Row label="Model" value={machine.model_type === "omnianomaly" ? "OmniAnomaly" : "LSTM Autoencoder"} hint="Model artifact currently serving this machine." />
        <Row label="Sensors" value={String(machine.n_features)} hint="Number of sensor channels the model reads." />
        <Row label="Window length" value={`${machine.seq_len} rows`} hint="Readings the model looks at together to judge each moment." />
        <Row label="Smoothing" value={fmtNum(machine.ema_alpha)} hint="How quickly the score reacts. Lower is smoother but slower." />
        <Row label="Threshold mode" value={machine.threshold_mode} hint="Which threshold line decides when a reading is an anomaly." />
        <Row label="Static threshold" value={fmtNum(machine.threshold_static)} hint="Fixed limit set when the model was trained." />
        <Row label="Dynamic window" value={`${machine.dyn_window} rows`} hint={`Recent history used for the moving threshold (mean + ${machine.k}× spread).`} />
        {sc && (
          <>
            <p className="eyebrow mt-3">Score settings</p>
            {sc.clip_margin !== undefined && <Row label="Clip margin" value={fmtNum(sc.clip_margin)} hint="Caps extreme sensor errors so one glitch can't dominate." />}
            {sc.tail !== undefined && <Row label="Tail" value={fmtNum(sc.tail)} hint="Only the most recent part of the window counts toward the score." />}
            {sc.normalize !== undefined && <Row label="Normalize" value={String(sc.normalize)} hint="Each sensor's error is scaled by its normal error, so sensors compare fairly." />}
            {sc.topk !== undefined && <Row label="Top-k" value={String(sc.topk)} hint="Score uses only the k worst sensors, so a single failing sensor stands out." />}
          </>
        )}
      </PopoverContent>
    </Popover>
  );
}
