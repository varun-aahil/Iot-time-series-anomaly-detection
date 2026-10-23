const pad = (n: number) => String(n).padStart(2, "0");

export const fmtTime = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });

export const fmtClock = (iso: string) =>
  new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", second: "2-digit" });

export const fmtShortClock = (iso: string) =>
  new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });

export const fmtDuration = (s: number) => {
  if (s < 60) return `${Math.round(s)}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`;
  return `${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m`;
};

/** 3 significant digits; exponent notation below 0.001. */
export const fmtNum = (n: number | null | undefined) => {
  if (n === null || n === undefined || !Number.isFinite(n)) return "—";
  if (n === 0) return "0";
  if (Math.abs(n) < 0.001) return n.toExponential(2);
  if (Math.abs(n) >= 1e6) return n.toExponential(2);
  return String(Number(n.toPrecision(3)));
};

export const fmtRatio = (r: number) => `${r >= 10 ? Math.round(r) : Number(r.toPrecision(2))}x`;

/** Local wall-clock string Plotly can draw without shifting to UTC. */
export function toPlotTime(iso: string | number | Date) {
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

/** Inverse of toPlotTime: Plotly local string -> epoch ms. */
export function fromPlotTime(s: string) {
  const [date, time = "00:00:00"] = s.trim().split(/[ T]/);
  const [y, mo, d] = date!.split("-").map(Number);
  const [h, mi, secRaw] = time.split(":");
  const sec = Number(secRaw ?? 0);
  return new Date(y!, (mo ?? 1) - 1, d ?? 1, Number(h ?? 0), Number(mi ?? 0), Math.floor(sec), Math.round((sec % 1) * 1000)).getTime();
}

export function tzName() {
  try {
    const part = new Intl.DateTimeFormat(undefined, { timeZoneName: "short" }).formatToParts(new Date()).find((p) => p.type === "timeZoneName");
    return part?.value ?? "local";
  } catch {
    return "local";
  }
}

export function fmtAgo(fromMs: number, nowMs: number) {
  const s = Math.max(0, Math.round((nowMs - fromMs) / 1000));
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}
