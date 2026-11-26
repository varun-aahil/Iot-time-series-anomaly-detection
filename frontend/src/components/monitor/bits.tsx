import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Hourglass, Radio, WifiOff } from "lucide-react";
import type { MachineInfo, ModelOption, ModelType } from "@/api";
import { onConnectionChange } from "@/api/client";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";

export type MachineStatus = "normal" | "anomaly" | "warmup" | "waiting" | "missing";

/** Non-interactive status pill. */
export function StatusBadge({ status, detail, sub }: { status: MachineStatus; detail?: string | undefined; sub?: string | undefined }) {
  const cfg = {
    normal: { Icon: CheckCircle2, label: "Normal", cls: "border-normal/40 bg-normal/10 text-normal" },
    anomaly: { Icon: AlertTriangle, label: "Anomaly", cls: "border-anomaly/50 bg-anomaly/10 text-anomaly" },
    warmup: { Icon: Hourglass, label: "Warming up", cls: "border-warmup/40 bg-warmup/10 text-warmup" },
    waiting: { Icon: Radio, label: "Waiting for data", cls: "border-muted-foreground/30 bg-muted/40 text-muted-foreground" },
    missing: { Icon: AlertTriangle, label: "No scores", cls: "border-warning/40 bg-warning/10 text-warning" },
  }[status];
  return (
    <div className="flex flex-col items-end gap-0.5" role="status" aria-live="polite">
      <span className={cn("pointer-events-none inline-flex select-none items-center gap-1.5 rounded-full border px-3 py-1 text-sm font-semibold", cfg.cls)}>
        <cfg.Icon className="size-3.5" aria-hidden />
        {cfg.label}{detail ? ` · ${detail}` : ""}
      </span>
      {sub && <span className="text-xs text-muted-foreground">{sub}</span>}
    </div>
  );
}

export function ModelSelect({ models, value, onChange }: { models: ModelOption[]; value: ModelType; onChange: (value: ModelType) => void }) {
  return (
    <Select value={value} onValueChange={(next) => onChange(next as ModelType)}>
      <SelectTrigger className="tap h-11 w-56" aria-label="Detection model">
        <SelectValue placeholder="Select model" />
      </SelectTrigger>
      <SelectContent>
        {models.map((model) => (
          <SelectItem key={model.model_type} value={model.model_type} disabled={!model.available} className="min-h-11">
            {model.label}{model.available ? "" : " · training needed"}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export function MachineSelect({ machines, value, onChange }: { machines: MachineInfo[]; value: string | null; onChange: (id: string) => void }) {
  return (
    <Select value={value ?? ""} onValueChange={onChange}>
      <SelectTrigger className="tap h-11 w-56 font-mono" aria-label="Machine">
        <SelectValue placeholder="Select machine" />
      </SelectTrigger>
      <SelectContent>
        {machines.map((m) => (
          <SelectItem key={m.machine_id} value={m.machine_id} className="min-h-11 font-mono">
            {m.machine_id}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

/** Segmented button group (range presets, linear/log). */
export function Segmented<T extends string>({ options, value, onChange, label }: { options: { value: T; label: string }[]; value: T; onChange: (v: T) => void; label: string }) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-md border bg-card p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "h-9 rounded px-3 text-sm font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
            value === o.value ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function ConnectionBanner() {
  const [down, setDown] = useState(false);
  useEffect(() => onConnectionChange((ok) => setDown(!ok)), []);
  if (!down) return null;
  return (
    <div role="status" className="flex items-center justify-center gap-2 bg-anomaly px-4 py-2 text-sm font-medium text-anomaly-foreground">
      <WifiOff className="size-4" aria-hidden /> Can't reach the server, retrying…
    </div>
  );
}

export function Card({ title, actions, children, className }: { title?: string; actions?: React.ReactNode; children: React.ReactNode; className?: string | undefined }) {
  return (
    <section className={cn("panel p-4", className)}>
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="eyebrow">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}
