import { lazy, Suspense, useEffect, useState } from "react";
import type { PlotParams } from "react-plotly.js";
import { Skeleton } from "@/components/ui/skeleton";

const LazyPlot = lazy(async () => {
  const [{ default: Plotly }, { default: factory }] = await Promise.all([
    import("plotly.js-basic-dist-min"),
    import("react-plotly.js/factory"),
  ]);
  return { default: factory(Plotly) };
});

// Keep zoom, pan, reset and PNG download only.
const REMOVE = ["lasso2d", "select2d", "autoScale2d", "zoomIn2d", "zoomOut2d", "toggleSpikelines", "hoverClosestCartesian", "hoverCompareCartesian"] as const;

export function Plot({ config, ...props }: PlotParams & { height: number }) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const fallback = <Skeleton className="w-full" style={{ height: props.height }} />;
  if (!mounted) return fallback;
  return (
    <Suspense fallback={fallback}>
      <LazyPlot
        useResizeHandler
        style={{ width: "100%", height: props.height }}
        config={{
          displaylogo: false,
          responsive: true,
          modeBarButtonsToRemove: [...REMOVE],
          ...(config as object | undefined),
        } as PlotParams["config"]}
        {...props}
      />
    </Suspense>
  );
}
