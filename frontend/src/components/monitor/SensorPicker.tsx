import { useState } from "react";
import { Check, ChevronsUpDown, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { MAX_SENSORS } from "@/lib/monitor";
import { sensorColor, useChartColors } from "@/lib/theme";
import { cn } from "@/lib/utils";

type Props = { names: string[]; selected: number[]; blamed: number[]; onChange: (s: number[]) => void };

export function SensorPicker({ names, selected, blamed, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const c = useChartColors();
  const full = selected.length >= MAX_SENSORS;
  const toggle = (i: number) => {
    if (selected.includes(i)) onChange(selected.filter((x) => x !== i));
    else if (!full) onChange([...selected, i]);
  };
  const Dot = ({ i }: { i: number }) => <span className="size-2.5 shrink-0 rounded-full" style={{ backgroundColor: sensorColor(c.series, i) }} aria-hidden />;

  return (
    <div className="flex flex-wrap items-center gap-2">
      <ul className="flex flex-wrap gap-1.5" aria-label="Sensors shown">
        {selected.map((i) => (
          <li key={i} className="inline-flex h-8 items-center gap-1.5 rounded-full border bg-muted pl-2.5 pr-1 font-mono text-xs">
            <Dot i={i} />{names[i]}
            <button type="button" onClick={() => toggle(i)} aria-label={`Remove ${names[i]}`} className="rounded-full p-1 outline-none hover:bg-background focus-visible:ring-2 focus-visible:ring-ring">
              <X className="size-3" />
            </button>
          </li>
        ))}
      </ul>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button variant="outline" className="h-9" aria-label="Choose sensors">
            {selected.length}/{MAX_SENSORS} sensors <ChevronsUpDown className="opacity-60" />
          </Button>
        </PopoverTrigger>
        <PopoverContent align="end" className="w-72 p-0">
          <Command>
            <CommandInput placeholder={`Search ${names.length} sensors…`} />
            <div className="flex gap-1 border-b p-1.5">
              <Button size="sm" variant="ghost" disabled={!blamed.length} onClick={() => onChange(blamed.slice(0, MAX_SENSORS))}>Blamed sensors</Button>
              <Button size="sm" variant="ghost" disabled={!selected.length} onClick={() => onChange([])}>Clear</Button>
            </div>
            <CommandList className="max-h-72">
              <CommandEmpty>No sensor found.</CommandEmpty>
              <CommandGroup>
                {names.map((n, i) => {
                  const on = selected.includes(i);
                  return (
                    <CommandItem key={n} value={n} onSelect={() => toggle(i)} disabled={!on && full} className="font-mono text-xs">
                      <Check className={cn("size-4", on ? "opacity-100" : "opacity-0")} />
                      <Dot i={i} />
                      <span className="flex-1">{n}</span>
                      {blamed.includes(i) && <span className="text-[11px] text-anomaly">blamed</span>}
                    </CommandItem>
                  );
                })}
              </CommandGroup>
            </CommandList>
            {full && <p className="border-t px-3 py-2 text-xs text-muted-foreground">Maximum of {MAX_SENSORS} sensors. Remove one to add another.</p>}
          </Command>
        </PopoverContent>
      </Popover>
    </div>
  );
}
