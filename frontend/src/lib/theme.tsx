import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

type Mode = "light" | "dark";
const KEY = "iot-monitor-theme";
const Ctx = createContext<{ mode: Mode; toggle: () => void }>({ mode: "light", toggle: () => {} });

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<Mode>("light");
  useEffect(() => {
    const saved = window.localStorage.getItem(KEY) as Mode | null;
    const sys = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    setMode(saved ?? sys);
  }, []);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", mode === "dark");
  }, [mode]);
  const toggle = () =>
    setMode((m) => {
      const next = m === "dark" ? "light" : "dark";
      window.localStorage.setItem(KEY, next);
      return next;
    });
  return <Ctx.Provider value={{ mode, toggle }}>{children}</Ctx.Provider>;
}

export const useTheme = () => useContext(Ctx);

const SERIES_DARK = ["#5fd4c0", "#8db4ff", "#f4c160", "#e59cf0", "#9be27c", "#ffa86b", "#7fd8ff", "#ff9fb8", "#c9b6ff", "#d4d4d4", "#e8e07a", "#6fe0a0"];
const SERIES_LIGHT = ["#0f7d6d", "#2f5fc4", "#b3700a", "#9b3fb0", "#3f8a21", "#c25a12", "#0a7fa8", "#b8325f", "#5b45b5", "#4b5563", "#7a6b00", "#11804a"];

/** Stable colour per sensor index, shared by all charts and pickers. */
export function sensorColor(series: string[], index: number) {
  return series[index % series.length]!;
}

/** Resolve a CSS variable (any colour syntax, incl. oklch) to rgb() via canvas. */
function cssVarToRgb(name: string, fallback: string) {
  if (typeof document === "undefined") return fallback;
  const raw = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  if (!raw) return fallback;
  const ctx = document.createElement("canvas").getContext("2d");
  if (!ctx) return fallback;
  ctx.fillStyle = fallback;
  ctx.fillStyle = raw;
  ctx.fillRect(0, 0, 1, 1);
  const [r, g, b] = ctx.getImageData(0, 0, 1, 1).data;
  return `rgb(${r}, ${g}, ${b})`;
}

/** Plotly needs concrete colors; these mirror the CSS tokens per theme. */
export function useChartColors() {
  const { mode } = useTheme();
  const [surface, setSurface] = useState({ hoverBg: mode === "dark" ? "#22282f" : "#ffffff", hoverBorder: mode === "dark" ? "#333b45" : "#dde3e8", hoverText: mode === "dark" ? "#e6eaee" : "#1f2933" });
  useEffect(() => {
    // Wait a frame so the .dark class has been applied before reading tokens.
    const id = requestAnimationFrame(() =>
      setSurface({
        hoverBg: cssVarToRgb("--card", mode === "dark" ? "#22282f" : "#ffffff"),
        hoverBorder: cssVarToRgb("--border", "#888888"),
        hoverText: cssVarToRgb("--foreground", mode === "dark" ? "#e6eaee" : "#1f2933"),
      }),
    );
    return () => cancelAnimationFrame(id);
  }, [mode]);
  return useMemo(
    () =>
      mode === "dark"
        ? {
            mode, ...surface,
            text: "#e6eaee", grid: "#333b45", paper: "rgba(0,0,0,0)",
            score: "#5fd4c0", anomaly: "#ff7b6b", band: "rgba(255,123,107,0.16)",
            dyn: "#f4c160", stat: "#8db4ff", muted: "#9aa4ae",
            series: SERIES_DARK,
          }
        : {
            mode, ...surface,
            text: "#1f2933", grid: "#dde3e8", paper: "rgba(0,0,0,0)",
            score: "#0f7d6d", anomaly: "#c4362a", band: "rgba(196,54,42,0.10)",
            dyn: "#b3700a", stat: "#2f5fc4", muted: "#5b6672",
            series: SERIES_LIGHT,
          },
    [mode, surface],
  );
}
