import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import type { HistoryRow } from "@/api";
import { fmtClock, fmtRatio } from "@/lib/format";

/** Toast + "(n) " title prefix for anomalies arriving after the first load. */
export function useAnomalyAlert(machineId: string | null, rows: HistoryRow[]) {
  const [announce, setAnnounce] = useState("");
  const [unseen, setUnseen] = useState(0);
  const lastId = useRef<number | null>(null);
  const baseTitle = useRef<string | null>(null);

  useEffect(() => { lastId.current = null; }, [machineId]);

  useEffect(() => {
    let latest: HistoryRow | undefined;
    for (let i = rows.length - 1; i >= 0; i--) if (rows[i]!.is_anomaly) { latest = rows[i]; break; }
    if (!latest) return;
    if (lastId.current !== null && latest.id > lastId.current) {
      const top = latest.root_causes?.[0];
      const msg = `Anomaly on ${machineId}${top ? `: ${top.sensor_name}, ${fmtRatio(top.ratio)}` : ""}`;
      setAnnounce(`New anomaly on ${machineId} at ${fmtClock(latest.timestamp)}`);
      setUnseen((n) => n + 1);
      toast.error(msg, { id: "anomaly", description: fmtClock(latest.timestamp), onDismiss: () => setUnseen(0), action: { label: "Seen", onClick: () => setUnseen(0) } });
    }
    lastId.current = latest.id;
  }, [rows, machineId]);

  useEffect(() => {
    const clear = () => setUnseen(0);
    window.addEventListener("focus", clear);
    return () => window.removeEventListener("focus", clear);
  }, []);

  useEffect(() => {
    if (baseTitle.current === null) baseTitle.current = document.title.replace(/^\(\d+\) /, "");
    const base = document.title.replace(/^\(\d+\) /, "") || baseTitle.current;
    document.title = unseen ? `(${unseen}) ${base}` : base;
  }, [unseen]);

  useEffect(() => () => { document.title = document.title.replace(/^\(\d+\) /, ""); }, []);

  return announce;
}
