import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type HistoryParams, type HistoryResponse, type HistoryRow, type Incident } from "@/api";

const MACHINE_KEY = "iot-monitor-machine";
const MAX_ROWS = 2000;

export function useMachines() {
  return useQuery({ queryKey: ["machines"], queryFn: api.machines, refetchInterval: 15000, retry: true, retryDelay: 3000 });
}

export function useSelectedMachine(ids: string[] | undefined) {
  const [id, setId] = useState<string | null>(null);
  useEffect(() => {
    if (!ids?.length) return;
    setId((cur) => {
      if (cur && ids.includes(cur)) return cur;
      const saved = window.localStorage.getItem(MACHINE_KEY);
      return saved && ids.includes(saved) ? saved : (ids[0] ?? null);
    });
  }, [ids]);
  const select = useCallback((next: string) => {
    window.localStorage.setItem(MACHINE_KEY, next);
    setId(next);
  }, []);
  return [id, select] as const;
}

function usePageVisible() {
  const [visible, setVisible] = useState(true);
  useEffect(() => {
    const on = () => setVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", on);
    return () => document.removeEventListener("visibilitychange", on);
  }, []);
  return visible;
}

export function useLiveHistory(machineId: string | null, live: boolean) {
  const [rows, setRows] = useState<HistoryRow[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<string | null>(null);
  const [lastUpdate, setLastUpdate] = useState<Date | null>(null);
  const lastId = useRef<number | null>(null);
  const visible = usePageVisible();

  useEffect(() => {
    if (!machineId) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    setStatus("loading");
    setRows([]);
    setIncidents([]);
    lastId.current = null;
    const load = async () => {
      try {
        const res = await api.history({ machine_id: machineId, limit: 300 });
        if (cancelled) return;
        lastId.current = res.last_id;
        setRows(res.readings);
        setIncidents(res.incidents);
        setStatus("ready");
        setError(null);
        setLastUpdate(new Date());
      } catch (e) {
        if (cancelled) return;
        setStatus("error");
        setError(e instanceof Error ? e.message : "Failed to load");
        timer = setTimeout(load, 3000);
      }
    };
    load();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [machineId]);

  useEffect(() => {
    if (!machineId || !live || !visible || status !== "ready") return;
    let cancelled = false;
    const tick = async () => {
      try {
        const res = await api.history({
          machine_id: machineId,
          limit: 500,
          ...(lastId.current !== null ? { after_id: lastId.current } : {}),
        });
        if (cancelled) return;
        if (res.last_id !== null) lastId.current = res.last_id;
        if (res.readings.length) setRows((prev) => [...prev, ...res.readings].slice(-MAX_ROWS));
        setIncidents(res.incidents);
        setLastUpdate(new Date());
        setError(null);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "Polling failed");
      }
    };
    const iv = setInterval(tick, 2000);
    return () => {
      cancelled = true;
      clearInterval(iv);
    };
  }, [machineId, live, visible, status]);

  return { rows, incidents, status, error, lastUpdate };
}

export function useHistorySearch() {
  const [data, setData] = useState<HistoryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async (p: HistoryParams) => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.history(p));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load history");
    } finally {
      setLoading(false);
    }
  }, []);
  return { data, loading, error, run };
}
