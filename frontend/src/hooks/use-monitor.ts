import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type HistoryParams, type HistoryResponse, type HistoryRow, type Incident, type MachineInfo, type ModelType } from "@/api";

const MACHINE_KEY = "iot-monitor-machine";
const MODEL_KEY = "iot-monitor-model";
const MAX_ROWS = 2000;

export function useMachines(modelType: ModelType = "lstm_autoencoder") {
  return useQuery({ queryKey: ["machines", modelType], queryFn: () => api.machines(modelType), refetchInterval: 15000, retry: true, retryDelay: 3000 });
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

export function useSelectedModel(machineId: string | null, machine: MachineInfo | undefined) {
  const [modelType, setModelType] = useState<ModelType>("lstm_autoencoder");
  useEffect(() => {
    if (!machineId || !machine?.available_models.length) return;
    const saved = window.localStorage.getItem(`${MODEL_KEY}:${machineId}`) as ModelType | null;
    const selected = machine.available_models.find((option) => option.model_type === saved && option.available)
      ?? machine.available_models.find((option) => option.model_type === "lstm_autoencoder" && option.available)
      ?? machine.available_models.find((option) => option.available);
    if (selected) setModelType(selected.model_type);
  }, [machineId, machine]);
  const select = useCallback((next: ModelType) => {
    if (!machineId || !machine?.available_models.some((option) => option.model_type === next && option.available)) return;
    window.localStorage.setItem(`${MODEL_KEY}:${machineId}`, next);
    setModelType(next);
  }, [machineId, machine]);
  return [modelType, select] as const;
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

export function useLiveHistory(machineId: string | null, modelType: ModelType, live: boolean) {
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
      const res = await api.history({ machine_id: machineId, model_type: modelType, limit: MAX_ROWS });
        if (cancelled) return;
        lastId.current = res.last_id;
        setRows(res.readings);
        setIncidents(res.incidents);
        setStatus("ready");
        setError(null);
        setLastUpdate(res.readings.length ? new Date(res.readings[res.readings.length - 1]!.timestamp) : null);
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
  }, [machineId, modelType]);

  useEffect(() => {
    if (!machineId || !live || !visible || status !== "ready") return;
    let cancelled = false;
    const tick = async () => {
      try {
        const res = await api.history({
          machine_id: machineId,
          model_type: modelType,
          limit: 500,
          ...(lastId.current !== null ? { after_id: lastId.current } : {}),
        });
        if (cancelled) return;
        if (res.last_id !== null) lastId.current = res.last_id;
        if (res.readings.length) {
          setRows((prev) => [...prev, ...res.readings].slice(-MAX_ROWS));
          setLastUpdate(new Date(res.readings[res.readings.length - 1]!.timestamp));
        }
        setIncidents(res.incidents);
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
  }, [machineId, modelType, live, visible, status]);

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
